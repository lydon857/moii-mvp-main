"""
8PClaw QQ 机器人适配层 — 多租户版

核心流程：
  go-cqhttp 消息 → 识别是哪家店的机器人 → 路由到对应后端 → 回复

管理 API（供管理后台调用）：
  GET    /api/stores          — 列出所有已接入门店
  POST   /api/stores          — 注册新门店
  PUT    /api/stores/{id}     — 更新门店配置
  DELETE /api/stores/{id}     — 移除门店
"""

import re
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from config import HOST, PORT, CORS_ORIGINS
from dify_client import BackendClient
from cqhttp import send_private_msg, send_group_msg
from store_registry import registry, StoreConfig

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
logger = logging.getLogger("main")

app = FastAPI(
    title="8PClaw QQ Adapter",
    description="多租户 QQ 机器人适配层",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 每个门店一个独立的 BackendClient 实例（独立会话管理）
_clients: dict[str, BackendClient] = {}


def _get_client(store_id: str) -> BackendClient:
    if store_id not in _clients:
        _clients[store_id] = BackendClient()
    return _clients[store_id]


def _extract_text(raw_message: str) -> str:
    text = re.sub(r"\[CQ:[^\]]+\]", "", raw_message)
    return text.strip()


def _find_store_for_event(event: dict) -> StoreConfig | None:
    """根据消息事件找到对应的门店配置"""
    # 1. 私聊 → 通过 self_id（机器人 QQ 号）匹配
    self_id = str(event.get("self_id", ""))
    if self_id:
        store = registry.find_by_bot(self_id)
        if store:
            return store

    # 2. 群聊 → 通过群号匹配
    group_id = str(event.get("group_id", ""))
    if group_id:
        store = registry.find_by_group(group_id)
        if store:
            return store

    # 3. 回退：只有一个门店时直接用
    stores = registry.list_all()
    if len(stores) == 1:
        return stores[0]

    return None


# ── go-cqhttp 事件上报 ────────────────────────────────

@app.post("/cqhttp/event")
async def handle_event(request: Request):
    event = await request.json()

    if event.get("post_type") != "message":
        return JSONResponse(content={}, status_code=200)

    message_type = event.get("message_type")
    user_id = event.get("user_id", 0)
    raw_message = event.get("raw_message", "")

    # 找到对应门店
    store = _find_store_for_event(event)
    if not store:
        logger.warning(f"No store found for event: self_id={event.get('self_id')}, group={event.get('group_id')}")
        return JSONResponse(content={}, status_code=200)

    # 忽略机器人自己的消息
    if str(user_id) == store.bot_qq:
        return JSONResponse(content={}, status_code=200)

    client = _get_client(store.store_id)

    # ── 私聊 ──
    if message_type == "private":
        text = _extract_text(raw_message)
        if not text:
            return JSONResponse(content={}, status_code=200)

        logger.info(f"[{store.store_name}][私聊] {user_id}: {text}")
        reply = await client.chat(user_id=str(user_id), message=text)
        await send_private_msg(user_id, reply)
        return JSONResponse(content={}, status_code=200)

    # ── 群聊 ──
    if message_type == "group":
        group_id = event.get("group_id", 0)

        # 检查是否 @了机器人或包含触发词
        is_at = f"[CQ:at,qq={store.bot_qq}]" in raw_message
        text = _extract_text(raw_message)
        triggers = [store.bot_name, "小助手", "AI", "ai"]
        should_respond = is_at or any(text.startswith(t) for t in triggers)

        if not should_respond or not text:
            return JSONResponse(content={}, status_code=200)

        logger.info(f"[{store.store_name}][群:{group_id}] {user_id}: {text}")
        reply = await client.chat(user_id=str(user_id), message=text)
        await send_group_msg(group_id, reply, at_user=user_id)
        return JSONResponse(content={}, status_code=200)

    return JSONResponse(content={}, status_code=200)


# ── 门店管理 API（供管理后台调用）────────────────────

class StoreRegisterRequest(BaseModel):
    store_id: str
    store_name: str
    bot_qq: str
    allowed_groups: list[str] = []
    dify_api_key: str = ""
    bot_name: str = "小助手"


@app.get("/api/stores")
async def list_stores():
    """列出所有已接入的门店"""
    stores = registry.list_all()
    return {
        "total": len(stores),
        "stores": [
            {
                "store_id": s.store_id,
                "store_name": s.store_name,
                "bot_qq": s.bot_qq,
                "bot_name": s.bot_name,
                "allowed_groups": s.allowed_groups,
                "status": s.status,
                "active_sessions": len(_get_client(s.store_id).sessions) if s.store_id in _clients else 0,
            }
            for s in stores
        ],
    }


@app.post("/api/stores")
async def register_store(req: StoreRegisterRequest):
    """注册新门店（店长在后台提交 QQ 号后调用）"""
    config = StoreConfig(
        store_id=req.store_id,
        store_name=req.store_name,
        bot_qq=req.bot_qq,
        allowed_groups=req.allowed_groups,
        dify_api_key=req.dify_api_key,
        bot_name=req.bot_name,
    )
    registry.register(config)
    return {"status": "ok", "message": f"门店 {req.store_name} 已注册"}


@app.put("/api/stores/{store_id}")
async def update_store(store_id: str, req: StoreRegisterRequest):
    """更新门店配置"""
    config = StoreConfig(
        store_id=store_id,
        store_name=req.store_name,
        bot_qq=req.bot_qq,
        allowed_groups=req.allowed_groups,
        dify_api_key=req.dify_api_key,
        bot_name=req.bot_name,
    )
    registry.register(config)
    return {"status": "ok", "message": f"门店 {req.store_name} 已更新"}


@app.delete("/api/stores/{store_id}")
async def remove_store(store_id: str):
    """移除门店"""
    registry.remove(store_id)
    _clients.pop(store_id, None)
    return {"status": "ok", "message": "已移除"}


# ── 测试端点 ──────────────────────────────────────────

@app.post("/test")
async def test_chat(store_id: str = "", user_id: str = "test_user", message: str = "你好"):
    """模拟对话测试"""
    stores = registry.list_all()
    if store_id:
        store = registry.find_by_store(store_id)
    elif stores:
        store = stores[0]
    else:
        # 没有注册门店时用默认 client
        client = BackendClient()
        reply = await client.chat(user_id=user_id, message=message)
        return {"user_id": user_id, "message": message, "reply": reply}

    if not store:
        return {"error": f"门店 {store_id} 不存在"}

    client = _get_client(store.store_id)
    reply = await client.chat(user_id=user_id, message=message)
    return {"store": store.store_name, "user_id": user_id, "message": message, "reply": reply}


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "qq-adapter",
        "version": "0.2.0",
        "registered_stores": len(registry.list_all()),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=HOST, port=PORT, reload=True)
