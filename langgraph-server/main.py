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
import request_id  # noqa: E402,F401

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from config import AUDIO_MAX_UPLOAD_BYTES, SERVER_HOST, SERVER_PORT, STT_PROVIDER
from dify_compat import handle_chat_blocking, handle_chat_streaming
from conversation_store import learn_from_session, get_conversation_history
from db_pool import close_pool as close_db_pool
from mcp_server import router as mcp_router
from mcp_sse import router as mcp_sse_router
from tools import close_client
from skill_loader import preload_all as preload_skills
from request_id import install_tracing  # noqa: F811


@asynccontextmanager
async def lifespan(app: FastAPI):
    preload_skills()
    # 启动时从 Redis 加载意图关键词缓存
    from intent_cache import load_from_redis as load_intent_cache
    await load_intent_cache()
    # 预热：预取商品分类和列表数据到工具缓存
    await _warm_food_cache()
    # 后台定时刷新商品缓存（每 5 分钟）
    import asyncio
    refresh_task = asyncio.create_task(_periodic_food_refresh())
    # 后台定时生成用户画像（每 10 分钟）
    profile_task = asyncio.create_task(_periodic_profile_generation())
    yield
    refresh_task.cancel()
    profile_task.cancel()
    from tracing import flush as flush_tracing
    await flush_tracing()
    await close_client()
    await close_db_pool()
    from redis_client import close_redis
    await close_redis()


async def _warm_food_cache():
    """启动预热：预取商品分类和各分类下的商品列表到工具缓存"""
    import logging
    _log = logging.getLogger("warm_cache")
    try:
        from tools.registry import execute_tool
        # 1. 预取分类
        cat_result = await execute_tool("food.categories", {"site_id": "5009992233"})
        if not cat_result.get("success"):
            _log.warning("预热: food.categories 失败，跳过商品预取")
            return
        categories = cat_result["data"].get("data", [])
        _log.info("预热: 获取 %d 个分类", len(categories))
        # 2. 并行预取每个分类的商品
        import asyncio
        tasks = []
        for cat in categories:
            cat_id = cat.get("id")
            if cat_id:
                tasks.append(execute_tool("food.list", {"site_id": "5009992233", "category_id": cat_id}))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        ok = sum(1 for r in results if isinstance(r, dict) and r.get("success"))
        _log.info("预热: 预取 %d/%d 个分类商品成功", ok, len(tasks))
    except Exception:
        _log.warning("预热失败，不影响服务启动", exc_info=True)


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
            from profile_generator import generate_profiles_batch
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

if not API_AUTH_TOKEN:
    if _is_production:
        raise RuntimeError("LANGGRAPH_API_TOKEN 未设置，生产环境禁止启动")
    else:
        logging.warning("⚠️  LANGGRAPH_API_TOKEN 未设置 — 所有接口无认证保护！仅限开发环境")

# ── 简易速率限制（内存计数器，单实例场景够用）──────────────
import time as _time
from collections import defaultdict as _defaultdict

_rate_counters: dict[str, list[float]] = _defaultdict(list)
RATE_LIMIT_WINDOW = 60   # 秒
RATE_LIMIT_MAX = int(os.getenv("RATE_LIMIT_MAX", "30"))  # 每 IP 每分钟最大请求数

install_tracing(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def auth_and_rate_limit_middleware(request: Request, call_next):
    """Bearer Token 认证 + 速率限制，health 端点免认证"""
    # health 免认证；开发模式下 docs 免认证
    skip_auth_paths = {"/health"}
    if not _is_production:
        skip_auth_paths.update({"/docs", "/openapi.json"})
    if request.url.path in skip_auth_paths:
        return await call_next(request)
    # ── 认证 ──
    if API_AUTH_TOKEN:
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or auth[7:] != API_AUTH_TOKEN:
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
    # ── 速率限制 ──
    # 优先读 nginx 代理头，单机部署场景
    client_ip = (
        request.headers.get("X-Real-IP")
        or request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )
    now = _time.monotonic()
    reqs = _rate_counters[client_ip]
    # 清理过期记录
    cutoff = now - RATE_LIMIT_WINDOW
    _rate_counters[client_ip] = [t for t in reqs if t > cutoff]
    if len(_rate_counters[client_ip]) >= RATE_LIMIT_MAX:
        return JSONResponse({"error": "请求太频繁，请稍后再试"}, status_code=429)
    _rate_counters[client_ip].append(now)
    return await call_next(request)


# ── MCP 路由 ──────────────────────────────────────────────
app.include_router(mcp_router)       # REST 风格 MCP (/mcp/tools, /mcp/tools/call)
app.include_router(mcp_sse_router)   # 标准 MCP SSE 协议 (/sse, /messages)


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

@app.post("/v1/agent/chat")
async def agent_chat(req: AgentChatRequest, request: Request):
    """
    Dify Agent 通过 Function Calling 调用此接口。
    接收用户消息（含上下文），执行完整 LangGraph 编排，返回回复。

    全链路追踪:rid 优先级
      1. body.conversation_id(Dify 工具参数注入)
      2. header X-Request-ID(下游手动指定)
      3. middleware 自动生成
    """
    from request_id import _current_rid
    rid_from_body = (req.conversation_id or "").strip()
    if rid_from_body:
        _current_rid.set(rid_from_body)
    # 回退顺序:body → middleware 已设置的 rid(header 或自动生成)
    effective_rid = rid_from_body or _current_rid.get() or ""

    result = await handle_chat_blocking(
        query=req.query,
        conversation_id=effective_rid,
        user="dify-agent",
        inputs={},
    )
    return {
        "answer": result.get("answer", "抱歉，我没理解你的意思"),
        "trace_id": effective_rid,
    }


# ── 健康检查 ─────────────────────────────────────────────

@app.post("/v1/session/{session_id}/learn")
async def session_learn(session_id: int, paper_id: str = ""):
    """
    会话结束时触发画像学习（旧接口，兼容保留）。
    从对话历史中提取用户偏好，增量更新 user_profiles。
    """
    if not paper_id:
        return JSONResponse({"error": "paper_id 必填"}, status_code=400)
    try:
        result = await learn_from_session(session_id, paper_id)
        return result
    except Exception as e:
        logging.exception("session_learn failed")
        return JSONResponse({"error": "内部错误，请稍后重试"}, status_code=500)


class FlushRequest(BaseModel):
    paper_id: str = ""
    session_id: int | None = None
    site_id: str = ""  # 可选；不传则从 user_sessions.store_id 查


@app.post("/v1/session/{conversation_id}/flush")
async def session_flush(conversation_id: str, req: FlushRequest):
    """
    触发记忆提炼：从会话消息中提取事实写入 memory_facts。
    替代旧的 /learn 接口，使用新的 memory_writer。
    """
    if not req.paper_id:
        return JSONResponse({"error": "paper_id 必填"}, status_code=400)
    try:
        from memory_writer import extract_and_save_facts
        result = await extract_and_save_facts(
            conversation_id, req.paper_id,
            trigger="manual_flush",
            session_id=req.session_id,
            site_id=req.site_id,
        )
        return result
    except Exception:
        logging.exception("session_flush failed")
        return JSONResponse({"error": "内部错误，请稍后重试"}, status_code=500)


@app.get("/v1/session/{session_id}/history")
async def session_history(session_id: int, request: Request):
    """获取会话对话历史（需认证）"""
    if API_AUTH_TOKEN:
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or auth[7:] != API_AUTH_TOKEN:
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
    messages = await get_conversation_history(session_id)
    return {"session_id": session_id, "messages": messages, "count": len(messages)}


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

    from tools.audio import get_tts, tts_cache_get, tts_cache_set
    tts = await get_tts()

    cached = await tts_cache_get(text, provider=tts.name, voice=req.voice, rate=req.rate)
    if cached is not None:
        return Response(
            content=cached.audio,
            media_type=cached.content_type,
            headers={"X-TTS-Provider": tts.name, "X-TTS-Cache": "hit", "Cache-Control": "no-store"},
        )

    try:
        result = await tts.synthesize(text, voice=req.voice, rate=req.rate)
    except (ValueError, RuntimeError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except TimeoutError as e:
        return JSONResponse({"error": str(e)}, status_code=504)
    except Exception:
        logging.exception("audio_synthesize failed")
        return JSONResponse({"error": "内部错误，请稍后重试"}, status_code=500)

    await tts_cache_set(text, result, provider=tts.name, voice=req.voice, rate=req.rate)
    return Response(
        content=result.audio,
        media_type=result.content_type,
        headers={"X-TTS-Provider": tts.name, "X-TTS-Cache": "miss", "Cache-Control": "no-store"},
    )


@app.post("/v1/audio/transcribe")
async def audio_transcribe(request: Request):
    """音频 → 文本（STT 代理）。

    客户端 POST 原始音频字节，Content-Type 必填（audio/wav / audio/pcm 等）。
    W3 暂无凭证，STT provider 未实现 → 返回 501，待 aliyun/tencent 配好后上线。
    契约已定：客户端 POST body=audio bytes，response JSON = {"text": "..."}。
    """
    content_type = request.headers.get("Content-Type", "application/octet-stream")
    content_length = int(request.headers.get("Content-Length", "0") or 0)
    if content_length > AUDIO_MAX_UPLOAD_BYTES:
        return JSONResponse(
            {"error": f"音频超过上限 {AUDIO_MAX_UPLOAD_BYTES} 字节"},
            status_code=413,
        )

    try:
        from tools.audio import get_stt
        stt = await get_stt()
    except ValueError as e:
        # 未知 provider 名：配置错误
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

    audio = await request.body()
    if not audio:
        return JSONResponse({"error": "请求体为空"}, status_code=400)
    if len(audio) > AUDIO_MAX_UPLOAD_BYTES:
        return JSONResponse(
            {"error": f"音频超过上限 {AUDIO_MAX_UPLOAD_BYTES} 字节"},
            status_code=413,
        )

    try:
        text = await stt.transcribe(audio, content_type=content_type)
    except NotImplementedError as e:
        return JSONResponse(
            {"error": str(e) or "STT provider 未实现", "provider": stt.name},
            status_code=501,
        )
    except TimeoutError as e:
        return JSONResponse({"error": str(e)}, status_code=504)
    except Exception:
        logging.exception("audio_transcribe failed")
        return JSONResponse({"error": "内部错误，请稍后重试"}, status_code=500)

    return {"text": text, "provider": stt.name}


@app.get("/health")
async def health():
    return {"status": "ok", "version": "v8-langgraph"}


# ── 调试接口：查看图结构 ─────────────────────────────────

if not _is_production:
    @app.get("/v1/graph")
    async def graph_info():
        """调试接口：查看图结构（仅开发模式）"""
        from graph import compiled_graph
        return {
            "nodes": list(compiled_graph.get_graph().nodes.keys()),
            "description": "intake → router → dispatcher(多Agent并行) → aggregator",
        }


# ── 入口 ─────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=SERVER_HOST, port=SERVER_PORT, reload=True)
