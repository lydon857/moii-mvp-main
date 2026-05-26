"""
MOOI v8 — LangGraph Server 入口
对外暴露 Dify 兼容的 /v1/chat-messages 接口
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

# 配置日志级别，让 middleware 和 tools 的日志可见
logging.basicConfig(level=logging.INFO, format="%(asctime)s [rid=%(rid)s] %(name)s %(levelname)s %(message)s")
# 关键:必须在任何业务 import 之前注入 LogRecordFactory,否则模块 import 期间的日志会因缺 rid 字段崩
import core.request_id as request_id  # noqa: E402,F401

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from core.config import AUDIO_MAX_UPLOAD_BYTES, GUIDANCE_ENABLED, SERVER_HOST, SERVER_PORT, STT_PROVIDER
from apps.moii.dify_compat import handle_chat_blocking, handle_chat_streaming, validate_site_id
from memory.conversation_store import learn_from_session, get_conversation_history
from core.db_pool import close_pool as close_db_pool
from apps.moii.mcp_server import router as mcp_router
from apps.moii.mcp_sse import router as mcp_sse_router
from apps.moii.api_room import router as room_router
from apps.moii.api_livekit import router as livekit_router
from apps.moii.api_care import router as care_router
from apps.moii.api_voice_stream import router as voice_stream_router
from engine.tool_registry import close_client
from engine.skill_loader import preload_all as preload_skills, set_skills_dir
import apps.moii.tools  # noqa: F401  触发所有 @register_tool 装饰器（billing/user/fault/food/rag/memory_tool）
from core.request_id import install_tracing  # noqa: F811

# engine 是 app-agnostic，运行时由 app 指定 skills 目录
from pathlib import Path as _Path
set_skills_dir(_Path(__file__).resolve().parent / "skills")

# engine.post_process 不静态 import 任何 app（bot8p ↛ moii 边界契约）；moii 在导入期
# 把自己的 suggestion 渲染器注入，保证请求前已就绪（mirror set_skills_dir）。
from engine.post_process import register_suggestion_renderer as _register_suggestion_renderer
from apps.moii.suggestion_templates import render_suggestions as _moii_render_suggestions
_register_suggestion_renderer(_moii_render_suggestions)


@asynccontextmanager
async def lifespan(app: FastAPI):
    preload_skills()
    # [F2 + 5-vip H / PR2b] 启动时显式注册 APP，构建 namespaced Redis key
    # 防容器漏配 APP 时 fallback 到默认值污染 cache（5-vip 根因 1）
    import os as _os
    from engine.intent_cache import init_app as _init_intent_app
    _init_intent_app(_os.getenv("APP", "moii"))
    # 启动时从 Redis 加载意图关键词缓存 + 启动 Redis 健康检查（30s/次，失败时降级到 LRU）
    from engine.intent_cache import (
        load_from_redis as load_intent_cache,
        start_health_check as start_intent_cache_health,
    )
    await load_intent_cache()
    await start_intent_cache_health()
    # 预热：预取商品分类和列表数据到工具缓存
    await _warm_food_cache()
    # 后台定时刷新商品缓存（每 5 分钟）
    import asyncio
    refresh_task = asyncio.create_task(_periodic_food_refresh())
    # [Q9 task:#498 续作] 异步预热 LightRAG embedding（不阻塞 startup）
    # bge-m3 首次加载 + embedding 计算容易超过 8s LIGHTRAG_TIMEOUT 退到兜底
    lightrag_warmup_task = asyncio.create_task(_warm_lightrag())

    # ── L4 动作流 care rules 注册（Q5/MOII-324 + Q2/MOII-321）──
    # 启动期一次性加载 example.yaml → CareRulesEngine → 遍历 to_action_def 注册到
    # action_flow registry。运行时 action_flow_node 会按 priority 遍历 trigger，
    # 命中的 rule.execute() 写 state["action_flow_message"]，aggregator 末尾附在回复后。
    # 详见 docs/architecture/moii/L4_action_device_adjust_RFC_v0.1_2026-05-25.md
    _load_care_rules()
    # 后台定时生成用户画像（每 10 分钟）
    profile_task = asyncio.create_task(_periodic_profile_generation())
    # v0.4.1 care 极简版无需 recovery hook（状态全协程局部，连接断 = 状态自动清理）

    # F3：guidance 孤儿 session GC（GUIDANCE_ENABLED=true 才启动）
    gc_task = None
    if GUIDANCE_ENABLED:
        from engine import guidance_gc
        gc_task = asyncio.create_task(guidance_gc.run_forever())

    # ── W4 J1 (#95) LiveKit worker 内嵌（不再用独立 livekit-agent 容器）──
    # JobExecutorType.PROCESS：job 在子进程跑，独立 event loop / 资源 lifecycle，
    # 避开 THREAD 模式下"redis 主 loop 绑死 / DB pool 'attached to a different loop' /
    # STT executor shutdown 顺序乱"系列死锁（review #73 feiyu9090 5-11）。
    # 代价：子进程会重新 init langgraph 栈（skills / KB / Dify 客户端 / DB pool），
    # 单 job 冷启动多 1-2s，但避开生产死锁更重要。
    #
    # ⚠️ 双 URL：worker 连 SFU 走 docker-internal（LIVEKIT_INTERNAL_URL，默认 ws://livekit:7880），
    #   token 端点签给桌宠 host 用 LIVEKIT_URL（可能是 ws://<host-IP>:7880）。
    livekit_worker = None
    livekit_worker_task = None
    from core.config import LIVEKIT_ENABLED, LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET
    livekit_internal_url = os.getenv("LIVEKIT_INTERNAL_URL", "").strip() or LIVEKIT_URL
    if LIVEKIT_ENABLED and LIVEKIT_API_KEY and LIVEKIT_API_SECRET:
        try:
            # PROCESS 模式下子进程会重新 import silero，主线程预 import 不再必需，
            # 但留着无害（不影响子进程的 SileroPlugin 注册）。
            from livekit.plugins import silero as _silero  # noqa: F401
            from livekit.agents import Worker, WorkerOptions, JobExecutorType
            from apps.moii.services.voice.livekit_agent import entrypoint as lk_entrypoint
            livekit_worker = Worker(
                WorkerOptions(
                    entrypoint_fnc=lk_entrypoint,
                    job_executor_type=JobExecutorType.PROCESS,  # 子进程跑 job，独立 event loop
                    ws_url=livekit_internal_url,
                    api_key=LIVEKIT_API_KEY,
                    api_secret=LIVEKIT_API_SECRET,
                ),
                loop=asyncio.get_event_loop(),
            )
            livekit_worker_task = asyncio.create_task(livekit_worker.run())
            logging.getLogger(__name__).info(
                "LiveKit worker 已内嵌启动 (PROCESS 模式) → %s (token 签发 URL=%s)",
                livekit_internal_url, LIVEKIT_URL,
            )
        except Exception:
            logging.getLogger(__name__).warning("LiveKit worker 启动失败，HTTP 路径不受影响", exc_info=True)
            livekit_worker = None
    elif LIVEKIT_ENABLED:
        logging.getLogger(__name__).warning(
            "LIVEKIT_ENABLED=true 但缺 LIVEKIT_API_KEY/SECRET，跳过内嵌 worker"
        )

    yield

    # shutdown
    if livekit_worker is not None:
        # 0.11.x SDK 上 aclose() 可能不存在；getattr 兜底；wait_for 5s 防卡死
        aclose = getattr(livekit_worker, "aclose", None)
        if aclose is not None:
            try:
                await asyncio.wait_for(aclose(), timeout=5)
            except asyncio.TimeoutError:
                logging.getLogger(__name__).warning("LiveKit worker aclose 超时 5s，强制取消 task")
            except Exception:
                logging.getLogger(__name__).warning("LiveKit worker close 异常", exc_info=True)
    if livekit_worker_task is not None:
        livekit_worker_task.cancel()

    refresh_task.cancel()
    profile_task.cancel()
    lightrag_warmup_task.cancel()
    if gc_task is not None:
        gc_task.cancel()
    # intent_cache 健康检查 task cancel 必须在 close_redis 之前（task 还在用 redis client ping）
    from engine.intent_cache import stop_health_check as stop_intent_cache_health
    await stop_intent_cache_health()
    from core.tracing import flush as flush_tracing
    await flush_tracing()
    await close_client()
    await close_db_pool()
    from core.redis_client import close_redis
    await close_redis()


def _load_care_rules():
    """[Q5/MOII-324 + Q2/MOII-321] 加载 example.yaml 注册 care rules 到 action_flow registry。

    启动期一次性跑。每个 CareRule 转 ActionDef 注册，运行时 action_flow_node 按
    priority 遍历 trigger，命中的 execute() 写 state["action_flow_message"]，
    aggregator 末尾附在回复后让用户看到。

    跨 app 隔离：本函数只在 apps/moii/main.py 调用，注册的 engine.app_name="moii"。
    bot8p main.py 各自加载各自的 rules（多店 prod 各自 knowledge-base/care_rules/<site_id>.yaml）。

    YAML 找不到 / 解析错 → 静默跳过（log warn）。不阻塞 lifespan startup。
    """
    import logging as _logging
    from pathlib import Path as _Path

    _log = _logging.getLogger("care_rules_init")
    # apps/moii/main.py 在 repo/langgraph-server/apps/moii/，parents[3] 才是 repo root
    # parents[0]=apps/moii / parents[1]=apps / parents[2]=langgraph-server / parents[3]=repo root
    # knowledge-base 在 repo root（codex review v0.2 P1 修正 2026-05-25）
    yaml_path = (
        _Path(__file__).resolve().parents[3]
        / "knowledge-base"
        / "care_rules"
        / "example.yaml"
    )
    if not yaml_path.exists():
        _log.warning("care_rules YAML 未找到，跳过注册: %s", yaml_path)
        return
    try:
        from engine.care_rules_loader import parse_rules_yaml
        from engine.care_rules import CareRulesEngine, to_action_def
        from engine.action_flow import register_action

        yaml_text = yaml_path.read_text(encoding="utf-8")
        rules = parse_rules_yaml(yaml_text)
        engine = CareRulesEngine.from_rules(rules, app_name="moii")
        for rule in rules:
            register_action(to_action_def(rule, engine))
        _log.info("care_rules 已注册 %d 条规则: %s", len(rules), [r.name for r in rules])
    except Exception:
        _log.warning("care_rules 加载/注册失败，跳过（不阻塞 startup）", exc_info=True)


async def _warm_food_cache():
    """启动预热：预取当前部署门店的分类 + 各分类商品到工具缓存。

    site_id = UPSTREAM_AUTH_USERNAME (部署唯一可信源)，工具层自注入。"""
    import asyncio
    import logging
    from engine.tool_registry import execute_tool
    from core.config import UPSTREAM_AUTH_USERNAME

    _log = logging.getLogger("warm_cache")
    site_id = (UPSTREAM_AUTH_USERNAME or "").strip() or "(未配置)"
    try:
        cat_result = await execute_tool("food.categories", {})
        if not cat_result.get("success"):
            _log.warning("预热[%s]: food.categories 失败，跳过", site_id)
            return
        categories = cat_result["data"].get("data", [])
        _log.info("预热[%s]: 获取 %d 个分类", site_id, len(categories))
        tasks = [
            execute_tool("food.list", {"category_id": cat["id"]})
            for cat in categories if cat.get("id")
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        ok = sum(1 for r in results if isinstance(r, dict) and r.get("success"))
        _log.info("预热[%s]: 预取 %d/%d 个分类商品成功", site_id, ok, len(tasks))
    except Exception:
        _log.warning("预热[%s] 失败，不影响服务启动", site_id, exc_info=True)


async def _warm_lightrag():
    """[Q9 续作 task:#498] 启动预热：调一次 rag.faq dummy query，让 LightRAG 加载
    embedding 模型到 ollama 缓存，避免首次真实 user query 的 cold-start 超时
    （8s LIGHTRAG_TIMEOUT 经常打不住 bge-m3 模型首次加载 + embedding 计算）。

    现象（PR #136 Q9 e2e）：A 用户 4 次实测有 1 次首发 cold-start 触发 8s 超时，
    退到 `网吧热门排行` 兜底 query → Q9 query 改写效果归零。

    设计：
    - 仅在 RAG_BACKEND=lightrag 或 dual 时跑（dify 不走 LightRAG）
    - 非阻塞 startup（lifespan 用 asyncio.create_task 包，慢也不耽误服务接受请求）
    - 失败静默（不影响主流程）
    """
    import time
    import logging
    from engine.tool_registry import execute_tool
    from core.config import RAG_BACKEND

    _log = logging.getLogger("warm_lightrag")
    if RAG_BACKEND not in ("lightrag", "dual"):
        _log.info("预热[lightrag]: RAG_BACKEND=%s，跳过", RAG_BACKEND)
        return
    try:
        start = time.monotonic()
        # 用 rag.faq 而非 rag.game：faq 更通用、命中率高、不会污染 game catalog cache
        result = await execute_tool("rag.faq", {"query": "网吧服务"})
        elapsed = time.monotonic() - start
        if result.get("success"):
            chunks = (result.get("data") or {}).get("chunks") or []
            _log.info(
                "预热[lightrag]: rag.faq 命中 %d chunks (%.2fs) — embedding 已加载",
                len(chunks), elapsed,
            )
        else:
            _log.warning(
                "预热[lightrag]: rag.faq 调用失败 (%.2fs) — 首次真实 query 仍可能 cold-start",
                elapsed,
            )
    except Exception:
        _log.warning("预热[lightrag] 失败，不影响服务启动", exc_info=True)


FOOD_CACHE_REFRESH_INTERVAL = int(os.getenv("FOOD_CACHE_REFRESH_SEC", "300"))  # 默认 5 分钟


async def _periodic_food_refresh():
    """后台定时刷新商品分类和商品列表缓存"""
    import asyncio
    _log = logging.getLogger("warm_cache")
    while True:
        await asyncio.sleep(FOOD_CACHE_REFRESH_INTERVAL)
        _log.info("定时刷新: 开始重新预取商品数据")
        try:
            await _warm_food_cache()
        except Exception:
            _log.warning("定时刷新失败，下次重试", exc_info=True)


PROFILE_GEN_INTERVAL = int(os.getenv("PROFILE_GEN_INTERVAL_SEC", "600"))  # 默认 10 分钟


async def _periodic_profile_generation():
    """后台定时生成/更新用户画像"""
    import asyncio
    _log = logging.getLogger("profile_gen")
    # 首次延迟 2 分钟，等服务完全就绪
    await asyncio.sleep(120)
    while True:
        try:
            from memory.profile_generator import generate_profiles_batch
            count = await generate_profiles_batch()
            if count:
                _log.info("定时画像生成: %d 个用户", count)
        except Exception:
            _log.warning("定时画像生成失败", exc_info=True)
        await asyncio.sleep(PROFILE_GEN_INTERVAL)


DEPLOY_ENV = os.getenv("DEPLOY_ENV", "DEVELOPMENT").upper()
_is_production = DEPLOY_ENV == "PRODUCTION"

app = FastAPI(
    title="MOOI LangGraph Server",
    description="Dify + LangGraph 混合架构 — 意图路由 / 多步规划 / 跨域工具编排",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None if _is_production else "/docs",
    redoc_url=None,
    openapi_url=None if _is_production else "/openapi.json",
)

ALLOWED_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3001,http://localhost").split(",")
API_AUTH_TOKEN = os.getenv("LANGGRAPH_API_TOKEN", "")
# Token 分离：未显式设置时 fallback 到主 token，保持向后兼容
ADMIN_API_TOKEN = os.getenv("ADMIN_API_TOKEN", "") or API_AUTH_TOKEN
MCP_ROBOT_TOKEN = os.getenv("MCP_ROBOT_TOKEN", "") or API_AUTH_TOKEN

if not API_AUTH_TOKEN:
    if _is_production:
        raise RuntimeError("LANGGRAPH_API_TOKEN 未设置，生产环境禁止启动")
    else:
        logging.warning("⚠️  LANGGRAPH_API_TOKEN 未设置 — 所有接口无认证保护！仅限开发环境")

# ── 速率限制：按路径前缀分桶（chat / admin / mcp / default）────
import time as _time
from collections import defaultdict as _defaultdict

from apps.moii.api_routing import classify_bucket as _classify_bucket_raw, select_token as _select_token_raw

_rate_counters: dict[tuple[str, str], list[float]] = _defaultdict(list)
_rate_last_gc: float = 0.0
_RATE_GC_INTERVAL = 300.0  # 每 5 分钟清理一次不活跃 IP
RATE_LIMIT_WINDOW = 60  # 秒
# 各桶独立配额（每 IP 每分钟）
RATE_LIMIT_CHAT = int(os.getenv("RATE_LIMIT_CHAT", "30"))
RATE_LIMIT_ADMIN = int(os.getenv("RATE_LIMIT_ADMIN", "120"))
RATE_LIMIT_MCP = int(os.getenv("RATE_LIMIT_MCP", "60"))
RATE_LIMIT_DEFAULT = int(os.getenv("RATE_LIMIT_MAX", "30"))
RATE_LIMIT_AUDIO = int(os.getenv("RATE_LIMIT_AUDIO", "20"))     # 兜底（未来 /v1/audio/*）
# W5 S3 (#101) — 语音场景拆桶（voice_proxy_design §6 / 硬规则 #7）
RATE_LIMIT_STT = int(os.getenv("RATE_LIMIT_STT", "20"))         # FunASR 本地推理 CPU 重
RATE_LIMIT_TTS = int(os.getenv("RATE_LIMIT_TTS", "60"))         # edge-tts + Redis 缓存友好
RATE_LIMIT_LIVEKIT = int(os.getenv("RATE_LIMIT_LIVEKIT", "3"))  # 防刷 room；正常桌宠 1/分钟够


def _classify_bucket(path: str) -> tuple[str, int]:
    return _classify_bucket_raw(
        path,
        chat=RATE_LIMIT_CHAT,
        admin=RATE_LIMIT_ADMIN,
        mcp=RATE_LIMIT_MCP,
        stt=RATE_LIMIT_STT,
        tts=RATE_LIMIT_TTS,
        livekit=RATE_LIMIT_LIVEKIT,
        audio=RATE_LIMIT_AUDIO,
        default=RATE_LIMIT_DEFAULT,
    )


def _select_token(path: str) -> str:
    return _select_token_raw(
        path,
        default_token=API_AUTH_TOKEN,
        admin_token=ADMIN_API_TOKEN,
        mcp_token=MCP_ROBOT_TOKEN,
    )


install_tracing(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Internal-Token"],
)


@app.middleware("http")
async def auth_and_rate_limit_middleware(request: Request, call_next):
    """Bearer Token 认证（分 admin/mcp/default）+ 速率限制（按路径桶）。"""
    # CORS preflight 直接放行：浏览器故意不带 Authorization 发 OPTIONS，
    # 若被 auth 401，后续 CORSMiddleware 根本没机会写 Allow-Origin 头，
    # 浏览器就永远 CORS blocked。rate limit 也不该统计 preflight。
    if request.method == "OPTIONS":
        return await call_next(request)

    path = request.url.path
    # 免认证：health 永远；dev 下 docs
    skip_auth_paths = {"/health"}
    if not _is_production:
        skip_auth_paths.update({"/docs", "/openapi.json"})
    if path in skip_auth_paths:
        return await call_next(request)

    # ── 认证 ──
    expected_token = _select_token(path)
    if expected_token:
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or auth[7:] != expected_token:
            return JSONResponse({"error": "Unauthorized"}, status_code=401)

    # ── 速率限制 ──
    client_ip = (
        request.headers.get("X-Real-IP")
        or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )
    bucket, limit = _classify_bucket(path)
    key = (client_ip, bucket)
    now = _time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW
    _rate_counters[key] = [t for t in _rate_counters[key] if t > cutoff]

    # 定期淘汰不活跃 IP，防止 dict 无限增长
    global _rate_last_gc
    if now - _rate_last_gc > _RATE_GC_INTERVAL:
        _rate_last_gc = now
        stale = [k for k, v in _rate_counters.items() if not v and k != key]
        for k in stale:
            del _rate_counters[k]
    if len(_rate_counters[key]) >= limit:
        return JSONResponse(
            {"error": "请求太频繁，请稍后再试", "bucket": bucket},
            status_code=429,
        )
    _rate_counters[key].append(now)
    return await call_next(request)


# ── MCP 路由 ──────────────────────────────────────────────
app.include_router(mcp_router)       # REST 风格 MCP (/mcp/tools, /mcp/tools/call)
app.include_router(mcp_sse_router)   # 标准 MCP SSE 协议 (/sse, /messages)
app.include_router(room_router)      # W4 D1 — POST /v1/room/{id}/ack
app.include_router(livekit_router)   # W4 H0 — POST /v1/livekit/token
app.include_router(care_router)      # v0.4.1 patch — care 极简版 (stream / inspect)
app.include_router(voice_stream_router)  # W4 — WS /v1/voice/stream（端侧 STT 文本上行 + 流式 TTS）


# ── 请求模型 ─────────────────────────────────────────────

class ChatRequest(BaseModel):
    query: str
    inputs: dict = Field(default_factory=dict)
    response_mode: str = "streaming"  # blocking | streaming
    conversation_id: str = ""
    user: str = ""


# ── Dify 兼容接口 ────────────────────────────────────────

@app.post("/v1/chat-messages")
async def chat_messages(req: ChatRequest):
    """
    Dify 兼容的 chat API。
    webapp-conversation 直接调用此接口，格式与 Dify 完全一致。
    """
    validate_site_id(req.inputs)
    if req.response_mode == "streaming":
        return StreamingResponse(
            handle_chat_streaming(
                query=req.query,
                conversation_id=req.conversation_id,
                user=req.user,
                inputs=req.inputs,
            ),
            media_type="text/event-stream",
        )
    else:
        result = await handle_chat_blocking(
            query=req.query,
            conversation_id=req.conversation_id,
            user=req.user,
            inputs=req.inputs,
        )
        return JSONResponse(content=result)


# ── Dify Function Calling 工具接口 ────────────────────────

class AgentChatRequest(BaseModel):
    query: str
    conversation_id: str = ""

# 迁移截止日：W4 评估流量后决定是否删除
AGENT_CHAT_SUNSET = "Fri, 16 May 2026 00:00:00 GMT"


@app.post("/v1/agent/chat", deprecated=True)
async def agent_chat(req: AgentChatRequest, request: Request):
    """
    [DEPRECATED] 请改用 POST /v1/chat-messages 配合 response_mode="blocking"。

    Dify Agent Function Calling 兼容接口。保留到 Sunset 日期。
    """
    from apps.moii.api_metrics import inc_deprecated_hit
    inc_deprecated_hit("agent_chat")
    logging.warning(
        "DEPRECATED endpoint /v1/agent/chat hit — 请迁移到 /v1/chat-messages (blocking)"
    )

    from core.request_id import _current_rid
    rid_from_body = (req.conversation_id or "").strip()
    if rid_from_body:
        _current_rid.set(rid_from_body)
    effective_rid = rid_from_body or _current_rid.get() or ""

    result = await handle_chat_blocking(
        query=req.query,
        conversation_id=effective_rid,
        user="dify-agent",
        inputs={},
    )
    return JSONResponse(
        content={
            "answer": result.get("answer", "抱歉，我没理解你的意思"),
            "trace_id": effective_rid,
        },
        headers={
            "Deprecation": "true",
            "Sunset": AGENT_CHAT_SUNSET,
            "Link": '</v1/chat-messages>; rel="successor-version"',
        },
    )


# ── 会话 / 记忆接口 ───────────────────────────────────────

SESSION_LEARN_SUNSET = "Fri, 16 May 2026 00:00:00 GMT"


@app.post("/v1/session/{session_id}/learn", deprecated=True)
async def session_learn(session_id: int, paper_id: str = ""):
    """
    [DEPRECATED] 请改用 POST /v1/session/{conversation_id}/flush。

    旧版画像学习入口，语义已被 memory_writer 的事实提炼替代。
    """
    from apps.moii.api_metrics import inc_deprecated_hit
    inc_deprecated_hit("session_learn")
    logging.warning(
        "DEPRECATED endpoint /v1/session/{id}/learn hit — 请迁移到 /v1/session/{conv}/flush"
    )

    if not paper_id:
        return JSONResponse({"error": "paper_id 必填"}, status_code=400)
    try:
        result = await learn_from_session(session_id, paper_id)
        return JSONResponse(
            content=result,
            headers={
                "Deprecation": "true",
                "Sunset": SESSION_LEARN_SUNSET,
                "Link": '</v1/session/{conversation_id}/flush>; rel="successor-version"',
            },
        )
    except Exception:
        logging.exception("session_learn failed")
        return JSONResponse({"error": "内部错误，请稍后重试"}, status_code=500)


class FlushRequest(BaseModel):
    paper_id: str = ""
    session_id: int | None = None
    site_id: str = ""  # 可选；不传则从 user_sessions.store_id 查


async def _do_flush(conversation_id: str, req: FlushRequest) -> dict:
    if not req.paper_id:
        raise ValueError("paper_id 必填")
    from memory.memory_writer import extract_and_save_facts
    return await extract_and_save_facts(
        conversation_id, req.paper_id,
        trigger="manual_flush",
        session_id=req.session_id,
        site_id=req.site_id,
    )


@app.post("/v1/conversation/{conversation_id}/flush")
async def conversation_flush(conversation_id: str, req: FlushRequest):
    """触发记忆提炼：从会话消息中提取事实写入 memory_facts。

    规范路径：conversation_id 为字符串（Dify 兼容），与内部 int session_id 区分。
    """
    try:
        return await _do_flush(conversation_id, req)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logging.exception("conversation_flush failed")
        return JSONResponse({"error": "内部错误，请稍后重试"}, status_code=500)


FLUSH_ALIAS_SUNSET = "Fri, 16 May 2026 00:00:00 GMT"


@app.post("/v1/session/{conversation_id}/flush", deprecated=True)
async def session_flush_alias(conversation_id: str, req: FlushRequest):
    """[DEPRECATED] 路径命名与 /history 的 int session_id 语义冲突。

    请迁移到 POST /v1/conversation/{conversation_id}/flush。
    """
    from apps.moii.api_metrics import inc_deprecated_hit
    inc_deprecated_hit("session_flush_alias")
    logging.warning(
        "DEPRECATED endpoint /v1/session/{conv}/flush hit — 请迁移到 /v1/conversation/{conv}/flush"
    )
    try:
        result = await _do_flush(conversation_id, req)
        return JSONResponse(
            content=result,
            headers={
                "Deprecation": "true",
                "Sunset": FLUSH_ALIAS_SUNSET,
                "Link": '</v1/conversation/{conversation_id}/flush>; rel="successor-version"',
            },
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except Exception:
        logging.exception("session_flush_alias failed")
        return JSONResponse({"error": "内部错误，请稍后重试"}, status_code=500)


@app.get("/v1/session/{session_id}/history")
async def session_history(
    session_id: int,
    limit: int = 100,
    offset: int = 0,
):
    """获取会话对话历史（需认证，中间件已拦截）。

    参数：
      limit:  1~500，默认 100
      offset: 分页偏移
    """
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    messages = await get_conversation_history(session_id, limit=limit, offset=offset)
    return {
        "session_id": session_id,
        "messages": messages,
        "count": len(messages),
        "limit": limit,
        "offset": offset,
    }


# ── Issue #50 管理端：未解决问题列表 + 处理 ────────────────

class ResolveRequest(BaseModel):
    resolved_answer: str = ""
    resolved_by: str = ""


@app.get("/admin/unresolved")
async def admin_list_unresolved(
    site_id: str = "",
    status: str = "pending",
    limit: int = 50,
    offset: int = 0,
):
    """列出 unresolved_questions（需认证，中间件已拦截）。

    参数：
      site_id: 必填，多店隔离硬约束
      status:  pending | resolved | ignored（默认 pending）
      limit:   最多返回条数（1~200）
      offset:  分页偏移
    """
    if not site_id:
        return JSONResponse({"error": "site_id 必填"}, status_code=400)
    if status not in ("pending", "resolved", "ignored", "all"):
        return JSONResponse({"error": "status 无效"}, status_code=400)
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))

    from core.db_pool import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        where_status = "" if status == "all" else "AND status = $2"
        params: list = [site_id]
        if status != "all":
            params.append(status)
        params.extend([limit, offset])
        rows = await conn.fetch(
            f"""
            SELECT id, paper_id, site_id, conversation_id, question,
                   intent, agent_name, trigger_reason, agent_response,
                   status, resolved_by, resolved_answer, resolved_at,
                   synced_to_platform, synced_at,
                   created_at, updated_at
              FROM unresolved_questions
             WHERE site_id = $1
               {where_status}
          ORDER BY created_at DESC
             LIMIT ${len(params) - 1} OFFSET ${len(params)}
            """,
            *params,
        )
        count_params = [site_id] + ([status] if status != "all" else [])
        total = await conn.fetchval(
            f"SELECT COUNT(*) FROM unresolved_questions WHERE site_id = $1 {where_status}",
            *count_params,
        )

    items = [dict(r) for r in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.post("/admin/unresolved/{uq_id}/resolve")
async def admin_resolve_unresolved(uq_id: int, req: ResolveRequest):
    """标记 resolved，可选回填 resolved_answer 供后续灌 FAQ。"""
    from core.db_pool import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE unresolved_questions
               SET status = 'resolved',
                   resolved_answer = NULLIF($2, ''),
                   resolved_by     = NULLIF($3, ''),
                   resolved_at     = NOW(),
                   updated_at      = NOW()
             WHERE id = $1
         RETURNING id, status, resolved_at
            """,
            uq_id, req.resolved_answer, req.resolved_by,
        )
    if not row:
        return JSONResponse({"error": "not found"}, status_code=404)
    return dict(row)


@app.post("/admin/unresolved/{uq_id}/ignore")
async def admin_ignore_unresolved(uq_id: int):
    """标记 ignored — 不灌 FAQ，不再出现在 pending 列表。"""
    from core.db_pool import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE unresolved_questions
               SET status = 'ignored',
                   updated_at = NOW()
             WHERE id = $1
         RETURNING id, status
            """,
            uq_id,
        )
    if not row:
        return JSONResponse({"error": "not found"}, status_code=404)
    return dict(row)


# ── Issue #50 批量操作 ─────────────────────────────────────

class BulkResolveRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)
    resolved_answer: str = ""
    resolved_by: str = ""


class BulkIgnoreRequest(BaseModel):
    ids: list[int] = Field(default_factory=list)


def _validate_bulk_ids(ids: list[int]) -> JSONResponse | None:
    if not ids:
        return JSONResponse({"error": "ids 不能为空"}, status_code=400)
    if len(ids) > 200:
        return JSONResponse({"error": "单次最多 200 条"}, status_code=400)
    return None


@app.post("/admin/unresolved/bulk_resolve")
async def admin_bulk_resolve(req: BulkResolveRequest):
    """批量标记 resolved。

    所有 ids 共用同一个 resolved_answer / resolved_by，
    若需每条独立答案请多次调单条接口。
    """
    err = _validate_bulk_ids(req.ids)
    if err is not None:
        return err
    from core.db_pool import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            UPDATE unresolved_questions
               SET status = 'resolved',
                   resolved_answer = NULLIF($2, ''),
                   resolved_by     = NULLIF($3, ''),
                   resolved_at     = NOW(),
                   updated_at      = NOW()
             WHERE id = ANY($1::bigint[])
         RETURNING id
            """,
            req.ids, req.resolved_answer, req.resolved_by,
        )
    updated_ids = [r["id"] for r in rows]
    return {
        "updated": len(updated_ids),
        "updated_ids": updated_ids,
        "not_found_ids": [i for i in req.ids if i not in updated_ids],
    }


@app.post("/admin/unresolved/bulk_ignore")
async def admin_bulk_ignore(req: BulkIgnoreRequest):
    """批量标记 ignored。"""
    err = _validate_bulk_ids(req.ids)
    if err is not None:
        return err
    from core.db_pool import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            UPDATE unresolved_questions
               SET status = 'ignored',
                   updated_at = NOW()
             WHERE id = ANY($1::bigint[])
         RETURNING id
            """,
            req.ids,
        )
    updated_ids = [r["id"] for r in rows]
    return {
        "updated": len(updated_ids),
        "updated_ids": updated_ids,
        "not_found_ids": [i for i in req.ids if i not in updated_ids],
    }


# ── 语音代理（W3 2026-04-14） ────────────────────────────

class SynthesizeRequest(BaseModel):
    text: str
    voice: str = ""   # 空 → 用 EDGE_TTS_VOICE 默认
    rate: str = ""    # 空 → 用 EDGE_TTS_RATE 默认


@app.post("/v1/audio/synthesize")
async def audio_synthesize(req: SynthesizeRequest):
    """文本 → 音频（TTS 代理）。

    默认 provider=edge（Edge-TTS 免费匿名），可通过 TTS_PROVIDER 切换。
    高频短句（≤ TTS_CACHE_MAX_TEXT）命中 Redis 缓存。
    返回二进制音频流，Content-Type 由 provider 决定（edge-tts 固定为 audio/mpeg）。
    """
    text = (req.text or "").strip()
    if not text:
        return JSONResponse({"error": "text 不能为空"}, status_code=400)

    from apps.moii.services.voice import voice_tts_service
    provider = await voice_tts_service.get_provider()

    cached = await voice_tts_service.cache_get(
        text, provider=provider.name, voice=req.voice, rate=req.rate,
    )
    if cached is not None:
        return Response(
            content=cached.audio,
            media_type=cached.content_type,
            headers={
                "X-TTS-Provider": provider.name,
                "X-TTS-Cache": "hit",
                "Cache-Control": "no-store",
            },
        )

    try:
        result = await voice_tts_service.synthesize(text, voice=req.voice, rate=req.rate)
    except (ValueError, RuntimeError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except TimeoutError as e:
        return JSONResponse({"error": str(e)}, status_code=504)
    except Exception:
        logging.exception("audio_synthesize failed")
        return JSONResponse({"error": "内部错误，请稍后重试"}, status_code=500)

    return Response(
        content=result.audio,
        media_type=result.content_type,
        headers={
            "X-TTS-Provider": provider.name,
            "X-TTS-Cache": "miss",
            "Cache-Control": "no-store",
        },
    )


@app.post("/v1/audio/transcribe")
async def audio_transcribe(request: Request):
    """音频 → 文本（STT 代理）。

    客户端 POST 原始音频字节，Content-Type 必填（audio/wav / audio/pcm 等）。
    W3 暂无凭证，STT provider 未实现 → 返回 501，待 aliyun/tencent 配好后上线。
    契约已定：客户端 POST body=audio bytes，response JSON = {"text": "..."}。
    """
    content_type = request.headers.get("Content-Type", "application/octet-stream")

    from apps.moii.services.voice import voice_stt_service
    try:
        provider = await voice_stt_service.get_provider()
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    except Exception:
        logging.exception("STT provider 初始化失败")
        return JSONResponse(
            {
                "error": "STT provider 未就绪",
                "hint": f"当前 STT_PROVIDER={STT_PROVIDER!r}，请先配置凭证",
            },
            status_code=501,
        )

    # 流式读取 body，强制字节上限（不信任 Content-Length）
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > AUDIO_MAX_UPLOAD_BYTES:
            return JSONResponse(
                {"error": f"音频超过上限 {AUDIO_MAX_UPLOAD_BYTES} 字节"},
                status_code=413,
            )
        chunks.append(chunk)
    audio = b"".join(chunks)
    if not audio:
        return JSONResponse({"error": "请求体为空"}, status_code=400)

    try:
        text = await voice_stt_service.transcribe(audio, content_type=content_type)
    except NotImplementedError as e:
        return JSONResponse(
            {"error": str(e) or "STT provider 未实现", "provider": provider.name},
            status_code=501,
        )
    except TimeoutError as e:
        return JSONResponse({"error": str(e)}, status_code=504)
    except Exception:
        logging.exception("audio_transcribe failed")
        return JSONResponse({"error": "内部错误，请稍后重试"}, status_code=500)

    return {"text": text, "provider": provider.name}


@app.get("/health")
async def health():
    from core.version import get_version
    return {"status": "ok", "app": "langgraph-moii", "version": get_version()}


@app.get("/admin/metrics")
async def admin_metrics():
    """返回内存计数器快照（走 ADMIN_API_TOKEN 校验）。

    包含两批埋点：
    - counters: api_metrics.snapshot() — site_id 缺失、deprecated 命中等业务计数
    - guidance: guidance_metrics.snapshot_all() — F3 加的 guidance session /
      step duration / LiveKit session duration 6 个指标
    进程重启后清零，用于轻量观察，非持久指标系统。
    """
    from apps.moii.api_metrics import snapshot
    from engine.guidance_metrics import snapshot_all as guidance_snapshot
    return {
        "counters": snapshot(),
        "guidance": guidance_snapshot(),
    }


# ── 调试接口：查看图结构 ─────────────────────────────────

@app.get("/admin/graph")
async def admin_graph_info():
    """查看图结构（生产/开发通用，走 ADMIN_API_TOKEN 校验）。"""
    from engine.graph import compiled_graph
    return {
        "nodes": list(compiled_graph.get_graph().nodes.keys()),
        "description": "intake → router → dispatcher(多Agent并行) → aggregator",
    }


# 兼容旧路径 /v1/graph —— 仅开发模式暴露
if not _is_production:
    @app.get("/v1/graph", deprecated=True)
    async def graph_info():
        from apps.moii.api_metrics import inc_deprecated_hit
        inc_deprecated_hit("v1_graph")
        from engine.graph import compiled_graph
        return JSONResponse(
            content={
                "nodes": list(compiled_graph.get_graph().nodes.keys()),
                "description": "intake → router → dispatcher(多Agent并行) → aggregator",
            },
            headers={
                "Deprecation": "true",
                "Link": '</admin/graph>; rel="successor-version"',
            },
        )


# ── 入口 ─────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("apps.moii.main:app", host=SERVER_HOST, port=SERVER_PORT, reload=True)
