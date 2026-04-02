"""
8PClaw v8 — LangGraph Server 入口
对外暴露 Dify 兼容的 /v1/chat-messages 接口
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

# 配置日志级别，让 middleware 和 tools 的日志可见
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from config import SERVER_HOST, SERVER_PORT
from dify_compat import handle_chat_blocking, handle_chat_streaming
from conversation_store import learn_from_session, get_conversation_history, close_pool as close_conv_pool
from session_store import close_pool as close_session_pool
from mcp_server import router as mcp_router
from mcp_sse import router as mcp_sse_router
from tools import close_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_client()
    await close_conv_pool()
    await close_session_pool()


app = FastAPI(
    title="8PClaw LangGraph Server",
    description="Dify + LangGraph 混合架构 — 意图路由 / 多步规划 / 跨域工具编排",
    version="0.1.0",
    lifespan=lifespan,
)

ALLOWED_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3001,http://localhost").split(",")
API_AUTH_TOKEN = os.getenv("LANGGRAPH_API_TOKEN", "")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    """简单 Bearer Token 认证，health 端点免认证"""
    if request.url.path in ("/health", "/docs", "/openapi.json"):
        return await call_next(request)
    if API_AUTH_TOKEN:
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or auth[7:] != API_AUTH_TOKEN:
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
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

@app.post("/v1/agent/chat")
async def agent_chat(req: AgentChatRequest):
    """
    Dify Agent 通过 Function Calling 调用此接口。
    接收用户消息（含上下文），执行完整 LangGraph 编排，返回回复。
    """
    result = await handle_chat_blocking(
        query=req.query,
        conversation_id="",
        user="dify-agent",
        inputs={},
    )
    return {"answer": result.get("answer", "抱歉，我没理解你的意思")}


# ── 健康检查 ─────────────────────────────────────────────

@app.post("/v1/session/{session_id}/learn")
async def session_learn(session_id: int, paper_id: str = ""):
    """
    会话结束时触发画像学习。
    从对话历史中提取用户偏好，增量更新 user_profiles。
    """
    if not paper_id:
        return JSONResponse({"error": "paper_id 必填"}, status_code=400)
    try:
        result = await learn_from_session(session_id, paper_id)
        return result
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/v1/session/{session_id}/history")
async def session_history(session_id: int):
    """获取会话对话历史"""
    messages = await get_conversation_history(session_id)
    return {"session_id": session_id, "messages": messages, "count": len(messages)}


@app.get("/health")
async def health():
    return {"status": "ok", "version": "v8-langgraph"}


# ── 调试接口：查看图结构 ─────────────────────────────────

@app.get("/v1/graph")
async def graph_info():
    from graph import compiled_graph
    return {
        "nodes": list(compiled_graph.get_graph().nodes.keys()),
        "description": "intake → router → dispatcher(多Agent并行) → aggregator",
    }


# ── 入口 ─────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=SERVER_HOST, port=SERVER_PORT, reload=True)
