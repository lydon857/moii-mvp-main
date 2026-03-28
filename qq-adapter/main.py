"""
8PClaw QQ 机器人适配层

接收 go-cqhttp 的消息事件 → 转发到 Dify Chatflow → 回复到 QQ

支持：
  - 私聊：直接对话
  - 群聊：@机器人 或包含触发词时响应
"""

import re
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from config import HOST, PORT, BOT_QQ_ID, BOT_NAME, ALLOWED_GROUPS
from dify_client import dify
from cqhttp import send_private_msg, send_group_msg

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
logger = logging.getLogger("main")

app = FastAPI(
    title="8PClaw QQ Adapter",
    description="go-cqhttp → Dify Chatflow 消息适配层",
    version="0.1.0",
)

# 解析允许的群列表
_allowed = set(ALLOWED_GROUPS.split(",")) - {""} if ALLOWED_GROUPS else set()


def _extract_text(raw_message: str) -> str:
    """从 CQ 码消息中提取纯文本，去掉 @、表情等"""
    # 移除 [CQ:xxx] 格式的特殊码
    text = re.sub(r"\[CQ:[^\]]+\]", "", raw_message)
    return text.strip()


def _is_at_bot(raw_message: str) -> bool:
    """检查消息是否 @了机器人"""
    return f"[CQ:at,qq={BOT_QQ_ID}]" in raw_message


def _should_respond_group(raw_message: str) -> bool:
    """判断群消息是否需要响应：@机器人 或包含触发词"""
    if _is_at_bot(raw_message):
        return True
    text = _extract_text(raw_message)
    triggers = [BOT_NAME, "小助手", "AI", "ai"]
    return any(text.startswith(t) for t in triggers)


# ── go-cqhttp 事件上报端点 ────────────────────────────

@app.post("/cqhttp/event")
async def handle_event(request: Request):
    """
    接收 go-cqhttp 的 HTTP POST 上报事件。
    go-cqhttp 配置:
      post:
        - url: http://localhost:8006/cqhttp/event
    """
    event = await request.json()
    post_type = event.get("post_type")

    # 只处理消息事件
    if post_type != "message":
        return JSONResponse(content={}, status_code=200)

    message_type = event.get("message_type")
    user_id = event.get("user_id", 0)
    raw_message = event.get("raw_message", "")

    # 忽略机器人自己的消息
    if str(user_id) == BOT_QQ_ID:
        return JSONResponse(content={}, status_code=200)

    # ── 私聊消息 ──
    if message_type == "private":
        text = _extract_text(raw_message)
        if not text:
            return JSONResponse(content={}, status_code=200)

        logger.info(f"[私聊] {user_id}: {text}")
        reply = await dify.chat(user_id=str(user_id), message=text)
        logger.info(f"[私聊] → {user_id}: {reply[:80]}...")

        await send_private_msg(user_id, reply)
        return JSONResponse(content={}, status_code=200)

    # ── 群聊消息 ──
    if message_type == "group":
        group_id = event.get("group_id", 0)

        # 检查是否在允许的群列表中
        if _allowed and str(group_id) not in _allowed:
            return JSONResponse(content={}, status_code=200)

        # 检查是否需要响应
        if not _should_respond_group(raw_message):
            return JSONResponse(content={}, status_code=200)

        text = _extract_text(raw_message)
        if not text:
            return JSONResponse(content={}, status_code=200)

        logger.info(f"[群聊:{group_id}] {user_id}: {text}")
        reply = await dify.chat(user_id=str(user_id), message=text)
        logger.info(f"[群聊:{group_id}] → {reply[:80]}...")

        await send_group_msg(group_id, reply, at_user=user_id)
        return JSONResponse(content={}, status_code=200)

    return JSONResponse(content={}, status_code=200)


# ── 管理端点 ──────────────────────────────────────────

@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "qq-adapter",
        "active_sessions": len(dify.sessions),
        "bot_qq": BOT_QQ_ID,
    }


@app.get("/sessions")
async def list_sessions():
    """查看当前活跃会话（调试用）"""
    return {
        "sessions": {
            uid: {"conversation_id": s["conversation_id"], "last_active": s["last_active"]}
            for uid, s in dify.sessions.items()
        }
    }


@app.post("/test")
async def test_chat(user_id: str = "test_user", message: str = "你好"):
    """模拟 QQ 消息，用于测试（不经过 go-cqhttp）"""
    reply = await dify.chat(user_id=user_id, message=message)
    return {"user_id": user_id, "message": message, "reply": reply}


# ── 启动入口 ──────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=HOST, port=PORT, reload=True)
