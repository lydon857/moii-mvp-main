"""
8P 店长 Agent (八哥) — FastAPI 入口

Port: 8200  APP=bot8p
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Awaitable, Callable
from pathlib import Path

# 必须最先 import，在任何业务 import 之前注入 LogRecordFactory
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [rid=%(rid)s] %(name)s %(levelname)s %(message)s",
)
import core.request_id as _request_id  # noqa: E402,F401

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from apps.bot8p.config import PERSONA_NAME, SERVER_PORT
from core.config import SERVER_HOST
from engine.skill_loader import (
    preload_all as preload_skills,
    register_app_persona,
    set_current_app,
    set_skills_dir,
)
from engine.tool_registry import close_client, BusinessError, UpstreamError
from engine.graph import build_graph
from apps.bot8p.nodes.router import bot8p_router_node
from apps.bot8p.nodes.intake import bot8p_intake_node
from apps.bot8p.nodes.dispatcher import bot8p_dispatcher_node
from core.state import Bot8pState
import httpx
from apps.bot8p import audit as _audit
from apps.bot8p import fast_path as _fast_path
from apps.bot8p.auth_operator import resolve_operator, set_operator, reset_operator
from apps.bot8p.responder import responder_post_hook, collect_tool_results
from engine.nodes.aggregator import aggregator_node as _aggregator_node
import apps.bot8p.tools  # noqa: F401 — 触发所有 @register_tool 装饰器
from datetime import datetime, timezone
from core.db_pool import get_pool
from core.pii import mask_pii_for_reply
from apps.bot8p.alerts import store as _alert_store

# 指定 bot8p 专属 skills 目录（必须在 preload_skills 之前）
set_skills_dir(Path(__file__).resolve().parent / "skills")

# bot8p 缺 skill.md 时的兜底人设：八哥（店长助理），不要漂回 moii 的「小墨/网吧」人设。
register_app_persona(
    "bot8p",
    "你是八哥，8P 店长助理。请帮助店长处理{intent}相关问题。",
)

_logger = logging.getLogger(__name__)

# F7 双跑切库后，bot8p 库须含这 5 张表（postgres-init/01-create-bot8p-tables.sql 建）。
_BOT8P_REQUIRED_TABLES: tuple[str, ...] = (
    "bot8p_operators",
    "bot8p_sessions",
    "bot8p_messages",
    "bot8p_route_logs",
    "bot8p_audit_log",
)


async def _ensure_bot8p_tables() -> None:
    """F7：启动时幂等校验 bot8p 库 5 张表齐全，缺失即 raise（fail-fast）。

    切库（DB_NAME=bot8p）后，建表靠 postgres-init 的 01-create-bot8p-tables.sql；
    若该 SQL 没跑（如旧数据卷升级绕过 init），缺表会让审计/会话静默写失败 ——
    宁可启动期立刻炸出来，也不要双跑期 reconcile 才发现一库数据全丢。
    仅在 DB_NAME=bot8p 时强制（DB_NAME=moii 的切库前形态不含这 5 张全表）。
    """
    if os.getenv("DB_NAME", "moii") != "bot8p":
        return
    from core.db_pool import get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename = ANY($1::text[])",
            list(_BOT8P_REQUIRED_TABLES),
        )
    present = {r["tablename"] for r in rows}
    missing = [t for t in _BOT8P_REQUIRED_TABLES if t not in present]
    if missing:
        raise RuntimeError(
            f"bot8p 库缺表，启动中止（请确认 postgres-init/01-create-bot8p-tables.sql 已执行）: {missing}"
        )
    _logger.info("F7：bot8p 库 5 张表齐全")


async def _ensure_alert_schema() -> None:
    """[M2-T3.G] 启动门：校验 3 张告警表齐全（bot8p_alert_rules / _events / _store_credentials），
    缺任一即 raise（fail-fast，同 _ensure_bot8p_tables）。仅 DB_NAME=bot8p 时强制。

    Why: 告警调度链路（run_alert_tick / recovery / threshold / token 续签）全依赖这 3 张表；
    缺表时调度器循环会每 tick 静默炸异常吞进 on_incident，不如启动期立刻挡住。
    """
    if os.getenv("DB_NAME", "moii") != "bot8p":
        return
    from core.db_pool import get_pool
    from apps.bot8p.alerts import store as _alert_store

    pool = await get_pool()
    async with pool.acquire() as conn:
        await _alert_store.check_schema(conn)  # 缺表抛 RuntimeError
    _logger.info("M2-T3：bot8p 库 3 张告警表齐全")


# ── [M2-T3.G] 主动告警调度：4 个周期任务 wrapper + Scheduler 构造 ──────────
#
# scheduler.PeriodicTask.fn 是零参 awaitable；下面把各 tick 包成零参 async。
# 需 conn 的 tick（threshold / token）各自从池 acquire 一条短连接并在 async with 内释放，
# 与 audit.py 既有写法一致；alert/recovery tick 的 conn 生命周期由 engine.py 内部 try/finally 管。


def _alert_now() -> "datetime":
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)


async def _alert_check_tick() -> None:
    from apps.bot8p.alerts import engine as alert_engine

    await alert_engine.run_alert_tick(_alert_now())


async def _alert_recovery_tick() -> None:
    from apps.bot8p.alerts import engine as alert_engine

    await alert_engine.run_recovery_tick(_alert_now())


async def _threshold_refresh_tick() -> None:
    from core.db_pool import get_pool
    from apps.bot8p.alerts import store as _alert_store
    from apps.bot8p.alerts import threshold_cache

    pool = await get_pool()
    async with pool.acquire() as conn:
        stores = await _alert_store.list_opt_in_stores(conn)
        await threshold_cache.refresh_all(conn, stores)


async def _token_refresh_tick() -> None:
    from core.db_pool import get_pool
    from apps.bot8p.alerts import credentials

    pool = await get_pool()
    async with pool.acquire() as conn:
        await credentials.refresh_expiring(conn)


def _write_scheduler_incident(name: str, count: int) -> None:
    """on_incident 回调：仅记 (task 名, 连续失败次数)。绝不记原始异常文本
    （repr 可能含上游凭据/明文，与 scheduler._loop 的安全约定一致）。"""
    _logger.error("告警调度任务连续失败：task=%s consecutive_failures=%d", name, count)


def _build_alert_scheduler() -> "Scheduler":
    """构造并注册 4 个告警周期任务的 Scheduler（不 start，便于单测断言注册结果）。"""
    from engine.scheduler import PeriodicTask, Scheduler

    scheduler = Scheduler(on_incident=_write_scheduler_incident)
    scheduler.register(PeriodicTask("alert_check_tick", _alert_check_tick, 300, jitter_s=15))
    scheduler.register(PeriodicTask("alert_recovery_tick", _alert_recovery_tick, 300, jitter_s=15))
    scheduler.register(PeriodicTask("threshold_refresh_tick", _threshold_refresh_tick, 3600, jitter_s=30))
    scheduler.register(PeriodicTask("token_refresh_tick", _token_refresh_tick, 600))
    return scheduler


async def _bot8p_aggregator_with_post(state: dict[str, Any]) -> dict[str, Any]:
    """M1 简化方案：aggregator 之后接 responder 4 重后置（schema/数字/PII/chitchat）。

    build_graph 的图形是 ...→aggregator→END，无独立 responder 节点；此处包一层，
    跑完默认 aggregator 再过 responder_post_hook，把后置结果写回 response。
    同步更新 AIMessage 内容，避免 PII 脱敏后 response 已脱敏但 messages 仍含明文。
    """
    from langchain_core.messages import AIMessage

    # langgraph 运行期传 dict，_aggregator_node 形参标 MoiiState（共用节点）；bot8p 复用现状
    partial = await _aggregator_node(state)  # type: ignore[arg-type]
    # v8.1 图无 executor 节点，state["tool_results"] 恒空；工具结果在 agent_results
    # 里（agent_results[].result.tool_calls）。抽成 responder 需要的 [{tool, data}]，
    # 否则 schema 校验 / 数字幻觉校验拿不到数据形同虚设（验收门 §11 要求实跑）。
    tool_results = collect_tool_results(state.get("agent_results", []))
    merged = {**state, **partial, "tool_results": tool_results}  # 给 hook 完整视图
    post = await responder_post_hook(merged)
    new_resp = post.get("response", partial.get("response", ""))
    partial["response"] = new_resp
    if partial.get("messages"):
        partial["messages"] = [AIMessage(content=new_resp)]
    return partial


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from engine.nodes.router import register_app_router_config
    from apps.bot8p.config import BOT8P_SEED_KEYWORDS, BOT8P_ROUTER_SYSTEM_HEADER
    # bot8p 没有 faq 技能（已替换为 knowledge），LLM 解析失败/输出非法意图时
    # 兜底落到 knowledge，避免审计日志里全是不存在的 "faq"。
    register_app_router_config(
        BOT8P_SEED_KEYWORDS,
        BOT8P_ROUTER_SYSTEM_HEADER,
        default_intent="knowledge",
    )

    preload_skills()  # type: ignore[no-untyped-call]  # 上游 engine.skill_loader.preload_all 未注解（存量 326）
    # [F2 + 5-vip H / PR2b] 启动时显式注册 APP，构建 namespaced Redis key
    # 防 bot8p 容器漏配 APP 时 fallback 到 moii 污染 cache（5-vip 根因 1）
    import os as _os
    from engine.intent_cache import init_app as _init_intent_app
    _init_intent_app(_os.getenv("APP", "bot8p"))
    # intent_cache：从 Redis 加载 + 启动 30s 健康检查（与 moii lifespan 对称）
    from engine.intent_cache import (
        load_from_redis as load_intent_cache,
        start_health_check as start_intent_cache_health,
    )
    await load_intent_cache()
    await start_intent_cache_health()

    # 显式触发 DB 初始化：_ensure_database 会在 postgres 系统库里 CREATE DATABASE moii
    # 并幂等建表（含 bot8p_audit_log）。失败只 warning，不阻断启动。
    # Why: bot8p 本身只有 audit 的 fire-and-forget 路径用到 DB，懒触发会把首次建库
    # 失败埋到静默吞异常里；启动时 await 一次，问题立刻暴露在启动日志。
    from core.db_pool import get_pool
    try:
        await get_pool()
        _logger.info("DB 初始化完成（主库 + bot8p_audit_log 就绪）")
    except Exception:
        _logger.exception("DB 初始化失败（审计落库将不可用，其他路径不受影响）")

    # [F7] 切库（DB_NAME=bot8p）后强制校验 5 张表齐全；缺表 fail-fast。
    # 故意不吞异常 —— 缺表是部署事故，必须挡在启动期。
    await _ensure_bot8p_tables()

    # [M2-T3.G] 告警 3 表启动门（同 F7 fail-fast）；调度链路全依赖这 3 表，缺表挡在启动期。
    await _ensure_alert_schema()

    # [F4 / 架构 v1.1 D11] L3 注入：用 bot8p 专属 RouterBase / IntakeBase 节点
    # 构图，而非走 engine.graph._LazyGraph 默认单例（= moii 默认节点）。
    # 节点已在 import 期实例化，这里只做 build_graph + compile，再覆盖
    # engine.graph.compiled_graph —— endpoint 在调用时从 engine.graph 取此名，
    # 故启动后端点自然用 bot8p 注入图；测试不跑 lifespan 时仍可 patch 此名。
    # ⚠️ 不变量：endpoint 必须在 handler 内部 late-import `compiled_graph`（勿在
    # 模块顶层 import），否则会绑定到这里被覆盖前的旧 _LazyGraph 单例。
    import engine.graph as _engine_graph
    # #149 P1.1：传 state_schema=Bot8pState，否则默认 MoiiState 只为 C 端字段建 channel，
    #   shop_id/store_id/shop_facts 等店长字段被 drop（含 audit store_id 来源 site_id）。
    # #149 P1.2：传 dispatcher_fn=bot8p_dispatcher_node，否则默认 MOII dispatcher 的
    #   context builder 只塞 C 端字段，丢店长侧上下文。
    # 下面这组忽略 —— bot8p 复用共用图的 dict-state 模式：节点 fn 形参是 dict，
    # build_graph 签名标 Callable[[MoiiState], ...]，运行期一致、静态不符（langgraph 现状）；
    # 末行 compiled_graph 字段标 _LazyGraph，赋 CompiledStateGraph 同属该复用模式。
    _engine_graph.compiled_graph = build_graph(  # type: ignore[assignment]
        router_fn=bot8p_router_node,  # type: ignore[arg-type]
        intake_fn=bot8p_intake_node,  # type: ignore[arg-type]
        dispatcher_fn=bot8p_dispatcher_node,  # type: ignore[arg-type]
        aggregator_fn=_bot8p_aggregator_with_post,  # type: ignore[arg-type]
        state_schema=Bot8pState,
    ).compile()

    # [F5] 显式登记 fast_path 系统直达工具（不靠 import 副作用），再断言就绪：
    # required 集合直接取自 fast_path 的单一来源，缺失即启动失败。
    from engine.tool_registry import (
        assert_allowlist_ready,
        assert_intent_coverage,
        register_system_caller,
    )
    _fast_path.register_fast_path_system_callers()
    assert_allowlist_ready("bot8p", required=set(_fast_path.FAST_PATH_SYSTEM_TOOLS))

    # [M2-T3 / AD5] 主动告警系统直达工具（精确串，非 glob）：3 类规则 + 风暴聚合。
    # 背景告警链路经 system scope 调用，须命中 SYSTEM_TOOL_ALLOWLIST[bot8p]。
    _ALERT_RULE_TYPES = ("device_offline", "revenue_drop", "occupancy_anomaly")
    _ALERT_SYSTEM_TOOLS = {f"m2.alert.{rt}" for rt in _ALERT_RULE_TYPES} | {"m2.alert.storm_aggregated"}
    for tool in _ALERT_SYSTEM_TOOLS:
        register_system_caller("bot8p", tool)
    assert_allowlist_ready("bot8p", _ALERT_SYSTEM_TOOLS)

    # [F5/P2-2] 强制配置断言：所有 bot8p LLM 可见工具必须显式声明 intent_categories
    # 或标记 system_only，杜绝漏配工具在 intent 路径默认放行。
    assert_intent_coverage({"manager", "goods", "order", "config", "knowledge"})

    # [M2-T3.G] 启动告警调度器（4 个周期任务）。放在最后：DB 池 / 告警表门 / 工具登记
    # 都就绪后才让后台 tick 跑，避免首 tick 抢在依赖就绪前。引用挂 app.state 供 shutdown 停。
    alert_scheduler = _build_alert_scheduler()
    await alert_scheduler.start()
    app.state.alert_scheduler = alert_scheduler

    _logger.info("%s 启动完成，skills 已预加载，告警调度已启动", PERSONA_NAME)
    yield
    # [M2-T3.G] 先停调度器（timeout 10s 内让在跑的 tick 收尾），再关 redis/db 池——
    # 否则 tick 还在用 conn 时池已关，会炸一片 finally。
    _alert_scheduler = getattr(app.state, "alert_scheduler", None)
    if _alert_scheduler is not None:
        await _alert_scheduler.stop(timeout_s=10)
    # intent_cache 健康检查 cancel 在 close_redis 之前（task 仍在用 redis client ping）
    from engine.intent_cache import stop_health_check as stop_intent_cache_health
    await stop_intent_cache_health()
    from core.tracing import flush as flush_tracing
    await flush_tracing()
    await close_client()  # type: ignore[no-untyped-call]  # 上游 engine.tool_registry.close_client 未注解（存量）
    from core.db_pool import close_pool as close_db_pool
    await close_db_pool()  # type: ignore[no-untyped-call]  # 上游 core.db_pool.close_pool 未注解（存量）
    from core.redis_client import close_redis
    await close_redis()


DEPLOY_ENV = os.getenv("DEPLOY_ENV", "DEVELOPMENT").upper()
_is_production = DEPLOY_ENV == "PRODUCTION"

app = FastAPI(
    title=f"{PERSONA_NAME} — 8P 店长 Agent",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None if _is_production else "/docs",
    redoc_url=None,
    openapi_url=None if _is_production else "/openapi.json",
)

ALLOWED_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3001,http://localhost").split(",")

# ── 速率限制 ──────────────────────────────────────────────
# OrderedDict 维护插入/活跃顺序，超出硬上限时从最旧的 key 淘汰（LRU）。
# 软上限触发主动 GC（不等 5 分钟定时），防伪造 IP 攻击在窗口内灌满内存。
_rate_counters: "OrderedDict[str, list[float]]" = OrderedDict()
_rate_last_gc: float = 0.0
_RATE_GC_INTERVAL = 60.0           # 从 300s 收紧到 60s
_RATE_KEY_SOFT_CAP = 5000          # 超过即主动 GC
_RATE_KEY_HARD_CAP = 10000         # 超过则按 LRU 淘汰最旧 key
RATE_LIMIT_WINDOW = 60
RATE_LIMIT_CHAT = int(os.getenv("RATE_LIMIT_CHAT", "30"))
# 只读 GET 端点独立限流桶（与聊天 30/min 隔离，避免 30s 轮询挤占聊天额度）
RATE_LIMIT_READ = int(os.getenv("RATE_LIMIT_READ", "120"))
_READ_PATHS = {"/api/alerts"}

# ── 可信代理白名单 ────────────────────────────────────────
# 仅当 socket 来源 IP 在这些 CIDR 内时，才认 X-Real-IP / X-Forwarded-For。
# 否则忽略这些头，直接用 socket.peer 做限流 key，防止伪造头绕过。
# 部署示例: TRUSTED_PROXIES=172.16.0.0/12,10.0.0.0/8（docker 内部 + 私网）
TRUSTED_PROXIES_RAW = os.getenv("TRUSTED_PROXIES", "")
_TRUSTED_PROXY_NETS: list[Any] = []
for _cidr in (s.strip() for s in TRUSTED_PROXIES_RAW.split(",") if s.strip()):
    try:
        _TRUSTED_PROXY_NETS.append(ipaddress.ip_network(_cidr, strict=False))
    except ValueError:
        logging.warning("TRUSTED_PROXIES: 无效 CIDR '%s'，跳过", _cidr)

if _is_production and not _TRUSTED_PROXY_NETS:
    logging.warning(
        "TRUSTED_PROXIES 未配置 — 忽略所有 X-Real-IP / X-Forwarded-For 头，"
        "直接用 socket.peer 做限流 key。如部署在 nginx/反代后请配置此环境变量。"
    )


def _is_trusted_peer(host: str) -> bool:
    if not _TRUSTED_PROXY_NETS or not host:
        return False
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(addr in net for net in _TRUSTED_PROXY_NETS)


def _gc_rate_counters(cutoff: float) -> None:
    """清掉所有 timestamps 都过期的 key；超硬上限时从最旧 key 起淘汰。"""
    stale = [k for k, v in _rate_counters.items() if not v or v[-1] <= cutoff]
    for k in stale:
        del _rate_counters[k]
    while len(_rate_counters) > _RATE_KEY_HARD_CAP:
        _rate_counters.popitem(last=False)

from core.request_id import install_tracing
install_tracing(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    # X-Operator-Id 是 per-operator 鉴权必带头（auth_and_rate_limit 读取）；不放行
    # 则浏览器跨域 preflight 拦掉带该头的请求，店长端 /api/chat 入口不可用。
    allow_headers=["Authorization", "Content-Type", "X-Operator-Id"],
)


@app.middleware("http")
async def auth_and_rate_limit(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    # 把当前 app 名注入 ContextVar，让 engine.skill_loader.run_skill_agent
    # 走 apps.bot8p.agents.base.run_react_agent，而非 moii 的实现。
    # FastAPI middleware 与 endpoint 同 task scope，ContextVar 自然透传。
    set_current_app("bot8p")

    if request.method == "OPTIONS":
        return await call_next(request)

    path = request.url.path
    skip_auth = {"/health"}
    if not _is_production:
        skip_auth.update({"/docs", "/openapi.json"})
    if path not in skip_auth:
        # ── per-operator 鉴权（决策 A：取代旧的全局共享 token）──
        # 调用方须带 Authorization: Bearer <operator_token> + X-Operator-Id。
        # resolve_operator 内部 dummy hash 拉平所有 401 路径 timing（防 operator 枚举）。
        token = request.headers.get("Authorization", "").removeprefix("Bearer ").encode()
        operator_id = request.headers.get("X-Operator-Id", "")
        scope = await resolve_operator(token, operator_id)
        if scope is None:
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        # store 越权 403：GET 类端点经 query 传 store_id 时生效（POST /api/chat 入口另有 D2 校验）
        requested_store = request.query_params.get("store_id")
        if requested_store and requested_store not in scope.store_ids:
            return JSONResponse({"error": "forbidden"}, status_code=403)
        ctx_token = set_operator(scope)
        request.state.operator = scope

        # ── 限流：聊天与只读 GET 分桶，互不挤占 ──
        is_read = request.method == "GET" and path in _READ_PATHS
        client_key = f"{scope.operator_id}:read" if is_read else scope.operator_id
        rate_limit = RATE_LIMIT_READ if is_read else RATE_LIMIT_CHAT

        now = time.monotonic()
        cutoff = now - RATE_LIMIT_WINDOW

        # 主动 GC：定时 OR 超过软上限（防 key flood 把内存撑爆）
        global _rate_last_gc
        if (
            now - _rate_last_gc > _RATE_GC_INTERVAL
            or len(_rate_counters) > _RATE_KEY_SOFT_CAP
        ):
            _rate_last_gc = now
            _gc_rate_counters(cutoff)

        # 取/建桶；存在则 move_to_end 做 LRU 触摸
        bucket = _rate_counters.get(client_key)
        if bucket is None:
            bucket = []
            _rate_counters[client_key] = bucket
        else:
            _rate_counters.move_to_end(client_key)
            bucket[:] = [t for t in bucket if t > cutoff]

        try:
            if len(bucket) >= rate_limit:
                return JSONResponse({"error": "请求太频繁，请稍后再试"}, status_code=429)
            bucket.append(now)
            return await call_next(request)
        finally:
            # ContextVar 必须在同 task scope reset，避免泄漏到下个请求
            reset_operator(ctx_token)

    return await call_next(request)


# ── 请求/响应模型 ─────────────────────────────────────────

class ChatRequest(BaseModel):
    query: str
    user_id: str = ""
    session_id: str = ""


class ChatResponse(BaseModel):
    reply: str
    intent: str = ""
    tool_calls: list[str] = []
    session_id: str = ""


# ── J6/F9：bot8p 跨请求 session 持久化（多轮 sticky clarify 依赖）─────
# 上一轮 aggregator 写出的 clarify_pending / last_intent 必须在下一轮请求恢复，
# 否则 router 的 sticky clarify 永远拿不到上一轮业务意图（图每轮 state 全新）。
# 仅恢复多轮 clarify 链所需字段；身份字段（site_id / operator_id / paper_id）唯一
# 可信源是鉴权 scope，绝不从 prior 覆盖。
async def _restore_session_carry(session_id: str, state: Bot8pState) -> None:
    """加载并把上一轮多轮 clarify 字段写回 initial state（best-effort，失败不阻断对话）。

    用显式 key 赋值而非 dict.update：仅这 3 个字段允许跨请求恢复，显式写法既保持
    Bot8pState 的 TypedDict 类型安全，也自文档化哪些字段才真正穿越请求边界。
    """
    if not session_id:
        return
    try:
        from memory.session_store import load_session
        prior = await load_session(session_id) or {}
    except Exception:
        _logger.warning("加载会话状态失败 session=%s", session_id, exc_info=True)
        return
    if "last_intent" in prior:
        state["last_intent"] = prior["last_intent"]
    if "clarify_pending" in prior:
        state["clarify_pending"] = prior["clarify_pending"]
    if "last_clarify_query" in prior:
        state["last_clarify_query"] = prior["last_clarify_query"]


async def _save_session_final(session_id: str, final_state: dict[str, Any]) -> None:
    """图跑完后持久化 final_state（best-effort，失败仅告警，不影响已生成的回复）。"""
    if not session_id:
        return
    try:
        from memory.session_store import save_session
        await save_session(session_id, final_state)
    except Exception:
        _logger.warning("会话状态持久化失败 session=%s", session_id, exc_info=True)


# ── 核心对话接口 ──────────────────────────────────────────

@app.post("/api/chat", response_model=ChatResponse)
async def api_chat(req: ChatRequest, request: Request) -> ChatResponse:
    """店长端单轮同步对话。"""
    from core.config import UPSTREAM_AUTH_USERNAME
    from core.state import Bot8pState
    from engine.graph import compiled_graph
    import uuid

    session_id = req.session_id or str(uuid.uuid4())
    site_id = (UPSTREAM_AUTH_USERNAME or "").strip()

    # ── D1：operator 身份唯一可信来源是鉴权 scope，不信请求体 req.user_id ──
    operator = request.state.operator          # auth_and_rate_limit 已注入
    operator_id = operator.operator_id

    # ── D2：单店部署下，配置 site_id 必须属于该 operator 授权门店 ──
    if site_id and operator.store_ids and site_id not in operator.store_ids:
        return ChatResponse(reply="无权访问该门店数据。", session_id=session_id)

    # ── Phase 3.2 §5：预路由级 fast_path 直达（绕过 router/LLM）──
    fast_hit = await _fast_path.try_fast_path(
        req.query, ctx={"site_id": site_id, "paper_id": operator_id}
    )
    if fast_hit is not None:
        _audit.schedule_audit(
            operator_id,
            fast_hit.intent,
            _fast_path.build_audit_state(fast_hit, site_id),
        )
        return ChatResponse(
            reply=fast_hit.reply,
            intent=fast_hit.intent,
            tool_calls=[fast_hit.tool_name],
            session_id=session_id,
        )

    initial_state: Bot8pState = {
        "messages": [],
        "conversation_id": session_id,
        "session_id": 0,
        "paper_id": operator_id,
        "machine_id": "",
        "user_name": req.user_id or "店长",
        "site_id": site_id,
        # operator 上下文同步入 state：dispatcher 启用 auth_gate / 上下文权限判断时依赖
        # operator_id + store_id ∈ store_ids，仅设 paper_id 不够（D2 已校验 site_id ∈ store_ids）。
        "operator_id": operator_id,
        "store_id": site_id,
        "store_ids": list(operator.store_ids),
        "user_memory": "",
        "auth_level": "identified",
        "input_modality": "text",
        "intent": "",
        "confidence": 0.0,
        "last_intent": "",
        "plan": [],
        "tool_results": [],
        "agent_results": [],
        "response": "",
    }

    # J6/F9：恢复上一轮多轮 clarify 上下文（sticky clarify 跨请求闭环）
    await _restore_session_carry(session_id, initial_state)

    # 注入用户消息
    from langchain_core.messages import HumanMessage
    initial_state["messages"] = [HumanMessage(content=req.query)]

    try:
        final_state = await compiled_graph.ainvoke(initial_state)
    except httpx.TimeoutException as e:
        # 区分 LLM 超时（Ollama/host.docker.internal）和上游超时（api-server-*）
        http_req = getattr(e, "request", None)
        host = (http_req.url.host if http_req else "") or ""
        if "ollama" in host or host.startswith("host.docker.internal"):
            _logger.warning("graph invoke LLM 超时 session=%s host=%s", session_id, host)
            reply = "大脑转得慢了点，刚才那条再说一次？"
        else:
            _logger.warning("graph invoke 上游超时 session=%s host=%s", session_id, host)
            reply = "上游响应超时，刚才那条可以稍后再问~"
        return ChatResponse(reply=reply, session_id=session_id)
    except UpstreamError as e:
        _logger.warning("graph invoke 上游不稳 session=%s: %s", session_id, e)
        return ChatResponse(
            reply="后端暂时不稳，待会儿再试。",
            session_id=session_id,
        )
    except BusinessError as e:
        _logger.warning("graph invoke 业务限制 session=%s: %s", session_id, e)
        return ChatResponse(
            reply=str(e) or "这条暂时没法处理，请联系管理员。",
            session_id=session_id,
        )
    except Exception:
        _logger.exception("graph invoke 失败 session=%s", session_id)
        return ChatResponse(
            reply="数据获取暂时出了点问题，请稍后再试。",
            session_id=session_id,
        )

    intent = final_state.get("intent", "")
    # v8.1 多 Agent 架构：工具调用记录在 agent_results[i].result.tool_calls，
    # 每个元素形如 {"tool": "manager.shift", "args": {...}, "result": {...}}。
    tool_calls: list[str] = []
    failed_errors: list[str] = []
    for agent_result in final_state.get("agent_results") or []:
        for tc in ((agent_result.get("result") or {}).get("tool_calls") or []):
            name = tc.get("tool")
            if not name:
                continue
            tool_calls.append(name)
            result = tc.get("result") or {}
            if isinstance(result, dict) and result.get("success") is False:
                err = result.get("error")
                if err:
                    failed_errors.append(str(err))

    reply = final_state.get("response", "")
    # 全部工具失败 = 不信任 LLM 编出的 reply（容易幻觉成"演示数据"），
    # 强制走兜底文案；任意一个工具成功就尊重 LLM 的合成结果。
    all_tools_failed = bool(tool_calls) and len(failed_errors) == len(tool_calls)
    if all_tools_failed or not reply:
        joined = " | ".join(failed_errors).lower()
        if "未配置" in joined or "site_id" in joined:
            reply = "部署配置有问题，请联系管理员。"
        elif "超时" in joined:
            reply = "上游响应超时，刚才那条可以稍后再问~"
        elif "http 5" in joined or "连接失败" in joined or "不可用" in joined:
            reply = "后端暂时不稳，待会儿再试。"
        elif not reply:
            reply = "暂时没有获取到数据，请稍后重试。"
        # else: all_tools_failed 但 error 不匹配任一类，保留 LLM 的 reply 兜底

    # J6/F9：持久化 final_state，下一轮同 session 才能恢复 clarify 上下文
    await _save_session_final(session_id, final_state)

    _audit.schedule_audit(operator_id, intent, final_state)

    return ChatResponse(
        reply=reply,
        intent=intent,
        tool_calls=tool_calls,
        session_id=session_id,
    )


# ── SSE 流式接口（Phase 3.2 §4）──────────────────────────


def _sse_event(event: str, data: dict[str, Any]) -> bytes:
    """SSE 帧序列化：`event: <name>\\ndata: <json>\\n\\n`。"""
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {payload}\n\n".encode("utf-8")


async def _stream_chat(
    req: ChatRequest,
    session_id: str,
    site_id: str,
    operator_id: str,
    store_ids: tuple[str, ...] = (),
) -> AsyncIterator[bytes]:
    """SSE 事件流生成器。

    事件序列（满足规划契约）：
    1. intent: 意图识别完成
    2. tool_call_start / tool_call_result: 每次工具调用前后
    3. token: LLM 输出逐字
    4. done: 包含 usage / latency
    """
    import uuid
    from core.state import Bot8pState
    from engine.graph import compiled_graph
    from langchain_core.messages import HumanMessage

    # 1) fast_path 优先
    t0 = time.monotonic()
    fast_hit = await _fast_path.try_fast_path(
        req.query, ctx={"site_id": site_id, "paper_id": operator_id}
    )
    if fast_hit is not None:
        yield _sse_event("intent", {"intent": fast_hit.intent, "confidence": 1.0, "fast_path": True})
        yield _sse_event("tool_call_start", {"tool": fast_hit.tool_name, "args": fast_hit.args})
        # 把上游真实 data 推给前端，方便 widget 直接渲染（不依赖 LLM 文本解析）
        _fast_data = (
            fast_hit.result.get("data")
            if isinstance(fast_hit.result, dict)
            else fast_hit.result
        )
        yield _sse_event(
            "tool_call_result",
            {"tool": fast_hit.tool_name, "success": True, "data": _fast_data},
        )
        for ch in fast_hit.reply:
            yield _sse_event("token", {"token": ch})
        elapsed = int((time.monotonic() - t0) * 1000)
        yield _sse_event("done", {"latency_ms": elapsed, "session_id": session_id, "fast_path": True})
        _audit.schedule_audit(
            operator_id,
            fast_hit.intent,
            _fast_path.build_audit_state(fast_hit, site_id),
        )
        return

    # 2) 标准 graph 路径
    initial_state: Bot8pState = {
        "messages": [HumanMessage(content=req.query)],
        "conversation_id": session_id,
        "session_id": 0,
        "paper_id": operator_id,
        "machine_id": "",
        "user_name": req.user_id or "店长",
        "site_id": site_id,
        # 与 /api/chat 同步：operator 上下文入 state（auth_gate / 上下文权限判断依赖）
        "operator_id": operator_id,
        "store_id": site_id,
        "store_ids": list(store_ids),
        "user_memory": "",
        "auth_level": "identified",
        "input_modality": "text",
        "intent": "",
        "confidence": 0.0,
        "last_intent": "",
        "plan": [],
        "tool_results": [],
        "agent_results": [],
        "response": "",
    }

    # J6/F9：恢复上一轮多轮 clarify 上下文（与 /api/chat 同步）
    await _restore_session_carry(session_id, initial_state)

    try:
        final_state = await compiled_graph.ainvoke(initial_state)
    except httpx.TimeoutException:
        yield _sse_event("intent", {"intent": "error", "confidence": 0.0})
        for ch in "上游响应超时，刚才那条可以稍后再问~":
            yield _sse_event("token", {"token": ch})
        yield _sse_event("done", {"error": "timeout", "session_id": session_id})
        return
    except (UpstreamError, BusinessError) as e:
        yield _sse_event("intent", {"intent": "error", "confidence": 0.0})
        for ch in (str(e) or "后端暂时不稳，待会儿再试。"):
            yield _sse_event("token", {"token": ch})
        yield _sse_event("done", {"error": "upstream", "session_id": session_id})
        return
    except Exception:
        _logger.exception("stream graph invoke 失败 session=%s", session_id)
        yield _sse_event("intent", {"intent": "error", "confidence": 0.0})
        for ch in "数据获取暂时出了点问题，请稍后再试。":
            yield _sse_event("token", {"token": ch})
        yield _sse_event("done", {"error": "exception", "session_id": session_id})
        return

    intent = final_state.get("intent", "")
    confidence = float(final_state.get("confidence", 0.0))
    yield _sse_event("intent", {"intent": intent, "confidence": confidence})

    # 工具调用回放（按 dispatcher 已执行的顺序补流式事件）
    for agent_result in final_state.get("agent_results") or []:
        for tc in ((agent_result.get("result") or {}).get("tool_calls") or []):
            tool = tc.get("tool", "")
            if not tool:
                continue
            yield _sse_event("tool_call_start", {"tool": tool, "args": tc.get("args") or {}})
            result = tc.get("result") or {}
            # 把上游真实 data 推给前端，方便 widget 直接渲染
            _payload = result.get("data") if isinstance(result, dict) else None
            yield _sse_event(
                "tool_call_result",
                {
                    "tool": tool,
                    "success": bool(result.get("success", True)),
                    "error": result.get("error", ""),
                    "data": _payload,
                },
            )

    # 逐字 token 输出（已合成完毕，按字符切片）
    reply = final_state.get("response", "")
    if not reply:
        # 兜底：从第一个成功 agent_result 取 answer
        for ar in final_state.get("agent_results") or []:
            ans = (ar.get("result") or {}).get("answer", "")
            if ans:
                reply = ans
                break
    if not reply:
        reply = "暂时没有获取到数据，请稍后重试。"

    for ch in reply:
        yield _sse_event("token", {"token": ch})

    elapsed = int((time.monotonic() - t0) * 1000)
    yield _sse_event(
        "done",
        {
            "latency_ms": elapsed,
            "session_id": session_id,
            "intent": intent,
        },
    )

    # J6/F9：持久化 final_state（done 事件已下发，不阻断流式响应体验）
    await _save_session_final(session_id, final_state)

    _audit.schedule_audit(operator_id, intent, final_state)


@app.post("/api/chat/stream")
async def api_chat_stream(req: ChatRequest, request: Request) -> StreamingResponse:
    """店长端流式 SSE 对话。事件序列：intent → tool_call_start/result → token... → done。"""
    from core.config import UPSTREAM_AUTH_USERNAME
    import uuid

    session_id = req.session_id or str(uuid.uuid4())
    site_id = (UPSTREAM_AUTH_USERNAME or "").strip()

    # ── D1：operator 身份取自鉴权 scope（auth_and_rate_limit 已注入）──
    operator = request.state.operator
    operator_id = operator.operator_id

    # ── D2：site_id 必须属于该 operator 授权门店 ──
    if site_id and operator.store_ids and site_id not in operator.store_ids:
        async def _denied() -> AsyncIterator[bytes]:
            yield _sse_event("intent", {"intent": "error", "confidence": 0.0})
            for ch in "无权访问该门店数据。":
                yield _sse_event("token", {"token": ch})
            yield _sse_event("done", {"error": "forbidden", "session_id": session_id})
        return StreamingResponse(_denied(), media_type="text/event-stream")

    return StreamingResponse(
        _stream_chat(req, session_id, site_id, operator_id, operator.store_ids),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.get("/api/alerts")
async def api_alerts(request: Request) -> JSONResponse:
    """只读告警 feed（通道 B）。鉴权/越权/限流由中间件保证；本端点收口 store 范围。

    安全不变量：store_ids 永远来自 scope —— 带 store_id 时中间件已校 ∈ scope（403），
    未带时兜底到 operator 全部 store_ids，绝不返回 scope 外门店。
    """
    op = request.state.operator
    store_id = request.query_params.get("store_id")
    store_ids = [store_id] if store_id else list(op.store_ids)

    since: datetime | None = None
    since_raw = request.query_params.get("since")
    if since_raw:
        try:
            since = datetime.fromisoformat(since_raw)
        except ValueError:
            return JSONResponse(
                {"success": False, "data": None, "error": "invalid_since"}, status_code=400
            )
        if since.tzinfo is None:
            since = since.replace(tzinfo=timezone.utc)

    try:
        limit = int(request.query_params.get("limit", "50"))
    except ValueError:
        limit = 50
    limit = max(1, min(limit, 200))

    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await _alert_store.list_recent_alerts(
                conn, store_ids=store_ids, since=since, limit=limit
            )
    except Exception:
        _logger.exception("api_alerts 查询失败 store_ids=%s", store_ids)
        return JSONResponse(
            {"success": False, "data": None, "error": "alerts_unavailable"}, status_code=500
        )

    data = [
        {
            "alert_id": r["alert_id"],
            "store_id": r["store_id"],
            "rule_type": r["rule_type"],
            "severity": r["severity"],
            "title": mask_pii_for_reply(r["title"] or ""),
            "body": mask_pii_for_reply(r["body"] or ""),
            "triggered_at": r["triggered_at"].isoformat() if r["triggered_at"] else None,
            "push_status": r["push_status"],
            "deeplink": r["deeplink"],
        }
        for r in rows
    ]
    return JSONResponse({
        "success": True, "data": data, "error": None,
        "meta": {"count": len(data), "limit": limit, "truncated": len(data) == limit},
    })


# ── 健康检查 ──────────────────────────────────────────────

@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "app": "langgraph-bot8p",
        "persona": PERSONA_NAME,
        "version": app.version,
    }


# ── 入口 ──────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("apps.bot8p.main:app", host=SERVER_HOST, port=SERVER_PORT, reload=True)
