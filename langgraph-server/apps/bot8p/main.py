"""
8P 店长 Agent (八哥) — FastAPI 入口

Port: 8200  APP=bot8p
"""

from __future__ import annotations

import logging
import os
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path

# 必须最先 import，在任何业务 import 之前注入 LogRecordFactory
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [rid=%(rid)s] %(name)s %(levelname)s %(message)s",
)
import core.request_id as _request_id  # noqa: E402,F401

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from apps.bot8p.config import PERSONA_NAME, SERVER_PORT
from core.config import SERVER_HOST
from engine.skill_loader import preload_all as preload_skills, set_skills_dir
from engine.tool_registry import close_client, BusinessError, UpstreamError
import httpx
from apps.bot8p import audit as _audit
import apps.bot8p.tools  # noqa: F401 — 触发所有 @register_tool 装饰器

# 指定 bot8p 专属 skills 目录（必须在 preload_skills 之前）
set_skills_dir(Path(__file__).resolve().parent / "skills")

_logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from engine.nodes.router import register_app_router_config
    from apps.bot8p.config import BOT8P_SEED_KEYWORDS, BOT8P_ROUTER_SYSTEM_HEADER
    register_app_router_config(BOT8P_SEED_KEYWORDS, BOT8P_ROUTER_SYSTEM_HEADER)

    preload_skills()
    from engine.intent_cache import load_from_redis as load_intent_cache
    await load_intent_cache()

    # 显式触发 DB 初始化：_ensure_database 会在 postgres 系统库里 CREATE DATABASE moii
    # 并幂等建表（含 bot8p_audit_log）。失败只 warning，不阻断启动。
    # Why: bot8p 本身只有 audit 的 fire-and-forget 路径用到 DB，懒触发会把首次建库
    # 失败埋到静默吞异常里；启动时 await 一次，问题立刻暴露在启动日志。
    from core.db_pool import get_pool
    try:
        await get_pool()
        _logger.info("DB 初始化完成（moii 库 + bot8p_audit_log 就绪）")
    except Exception:
        _logger.exception("DB 初始化失败（审计落库将不可用，其他路径不受影响）")

    _logger.info("%s 启动完成，skills 已预加载", PERSONA_NAME)
    yield
    from core.tracing import flush as flush_tracing
    await flush_tracing()
    await close_client()
    from core.db_pool import close_pool as close_db_pool
    await close_db_pool()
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
BOT8P_API_TOKEN = os.getenv("BOT8P_API_TOKEN", "")

if not BOT8P_API_TOKEN:
    if _is_production:
        raise RuntimeError("BOT8P_API_TOKEN 未设置，生产环境禁止启动")
    else:
        logging.warning("⚠️  BOT8P_API_TOKEN 未设置 — 所有接口无认证保护！仅限开发环境")

# ── 速率限制 ──────────────────────────────────────────────
_rate_counters: dict[str, list[float]] = defaultdict(list)
_rate_last_gc: float = 0.0
_RATE_GC_INTERVAL = 300.0
RATE_LIMIT_WINDOW = 60
RATE_LIMIT_CHAT = int(os.getenv("RATE_LIMIT_CHAT", "30"))

from core.request_id import install_tracing
install_tracing(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def auth_and_rate_limit(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)

    path = request.url.path
    skip_auth = {"/health"}
    if not _is_production:
        skip_auth.update({"/docs", "/openapi.json"})
    if path not in skip_auth:
        if BOT8P_API_TOKEN:
            auth = request.headers.get("Authorization", "")
            if not auth.startswith("Bearer ") or auth[7:] != BOT8P_API_TOKEN:
                return JSONResponse({"error": "Unauthorized"}, status_code=401)

        client_ip = (
            request.headers.get("X-Real-IP")
            or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or (request.client.host if request.client else "unknown")
        )
        now = time.monotonic()
        cutoff = now - RATE_LIMIT_WINDOW
        _rate_counters[client_ip] = [t for t in _rate_counters[client_ip] if t > cutoff]

        global _rate_last_gc
        if now - _rate_last_gc > _RATE_GC_INTERVAL:
            _rate_last_gc = now
            stale = [k for k, v in _rate_counters.items() if not v and k != client_ip]
            for k in stale:
                del _rate_counters[k]

        if len(_rate_counters[client_ip]) >= RATE_LIMIT_CHAT:
            return JSONResponse({"error": "请求太频繁，请稍后再试"}, status_code=429)
        _rate_counters[client_ip].append(now)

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


# ── 核心对话接口 ──────────────────────────────────────────

@app.post("/api/chat", response_model=ChatResponse)
async def api_chat(req: ChatRequest, request: Request):
    """店长端单轮同步对话。"""
    from core.config import UPSTREAM_AUTH_USERNAME
    from core.state import AgentState
    from engine.graph import compiled_graph
    import uuid

    session_id = req.session_id or str(uuid.uuid4())
    site_id = (UPSTREAM_AUTH_USERNAME or "").strip()

    initial_state: AgentState = {
        "messages": [],
        "conversation_id": session_id,
        "session_id": 0,
        "paper_id": req.user_id or "manager",
        "machine_id": "",
        "user_name": req.user_id or "店长",
        "site_id": site_id,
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

    # 注入用户消息
    from langchain_core.messages import HumanMessage
    initial_state["messages"] = [HumanMessage(content=req.query)]

    try:
        final_state = await compiled_graph.ainvoke(initial_state)
    except httpx.TimeoutException as e:
        # 区分 LLM 超时（Ollama/host.docker.internal）和上游超时（api-server-*）
        req = getattr(e, "request", None)
        host = (req.url.host if req else "") or ""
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

    _audit.schedule_audit(req.user_id or "", intent, final_state)

    return ChatResponse(
        reply=reply,
        intent=intent,
        tool_calls=tool_calls,
        session_id=session_id,
    )


# ── 健康检查 ──────────────────────────────────────────────

@app.get("/health")
async def health():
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
