"""
8PClaw v8 — LangGraph Server 入口
对外暴露 Dify 兼容的 /v1/chat-messages 接口
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from config import SERVER_HOST, SERVER_PORT
from dify_compat import handle_chat_blocking, handle_chat_streaming
from tools import close_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_client()


app = FastAPI(
    title="8PClaw LangGraph Server",
    description="Dify + LangGraph 混合架构 — 意图路由 / 多步规划 / 跨域工具编排",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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


# ── 健康检查 ─────────────────────────────────────────────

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
