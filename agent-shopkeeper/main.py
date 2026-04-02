"""
8PClaw 店长 Agent 服务

端点:
  POST /chat          — 同步对话（请求-响应）
  WS   /ws/{session}  — WebSocket 实时对话
  GET  /health        — 健康检查
"""

import json
import uuid
import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from config import HOST, PORT, CORS_ORIGINS
from agent import agent

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
logger = logging.getLogger("main")

app = FastAPI(
    title="8PClaw 店长 Agent",
    description="店长 AI 经营助手 — 基于 Qwen2.5 + Tool Calling",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── 数据模型 ──────────────────────────────────────────

class ChatRequest(BaseModel):
    message: str
    session_id: str = ""


class ChatResponse(BaseModel):
    reply: str
    session_id: str


# ── HTTP 端点 ─────────────────────────────────────────

@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    """同步对话接口 — 适合管理后台 HTTP 调用"""
    session_id = req.session_id or str(uuid.uuid4())[:8]
    logger.info(f"[{session_id}] User: {req.message}")

    try:
        reply = await agent.chat(session_id, req.message)
    except Exception as e:
        logger.error(f"[{session_id}] Agent error: {e}")
        reply = f"抱歉，处理请求时出错了：{e}"

    logger.info(f"[{session_id}] Agent: {reply[:100]}...")
    return ChatResponse(reply=reply, session_id=session_id)


# ── WebSocket 端点 ────────────────────────────────────

@app.websocket("/ws/{session_id}")
async def websocket_chat(ws: WebSocket, session_id: str):
    """WebSocket 实时对话 — 适合管理后台 Chat 面板"""
    await ws.accept()
    logger.info(f"[WS:{session_id}] Connected")

    try:
        while True:
            data = await ws.receive_text()

            try:
                msg = json.loads(data)
                user_message = msg.get("message", data)
            except json.JSONDecodeError:
                user_message = data

            logger.info(f"[WS:{session_id}] User: {user_message}")

            # 发送 "thinking" 状态
            await ws.send_json({"type": "status", "status": "thinking"})

            try:
                reply = await agent.chat(session_id, user_message)
            except Exception as e:
                logger.error(f"[WS:{session_id}] Agent error: {e}")
                reply = f"抱歉，处理请求时出错了：{e}"

            logger.info(f"[WS:{session_id}] Agent: {reply[:100]}...")
            await ws.send_json({"type": "reply", "content": reply})

    except WebSocketDisconnect:
        logger.info(f"[WS:{session_id}] Disconnected")


# ── 健康检查 ──────────────────────────────────────────

@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "agent-shopkeeper",
        "sessions": len(agent.sessions),
    }


# ── 启动入口 ──────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=HOST, port=PORT, reload=True)
