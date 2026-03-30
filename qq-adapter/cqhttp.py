"""go-cqhttp API 封装 — 发送 QQ 消息"""

import logging

import httpx

from config import CQHTTP_API, CQHTTP_TOKEN

logger = logging.getLogger("cqhttp")


async def send_private_msg(user_id: int, message: str):
    """发送私聊消息"""
    await _call_api("send_private_msg", {
        "user_id": user_id,
        "message": message,
    })


async def send_group_msg(group_id: int, message: str, at_user: int | None = None):
    """发送群消息，可选 @某人"""
    text = f"[CQ:at,qq={at_user}] {message}" if at_user else message
    await _call_api("send_group_msg", {
        "group_id": group_id,
        "message": text,
    })


async def _call_api(endpoint: str, data: dict):
    """调用 go-cqhttp HTTP API"""
    headers = {}
    if CQHTTP_TOKEN:
        headers["Authorization"] = f"Bearer {CQHTTP_TOKEN}"

    transport = httpx.AsyncHTTPTransport()
    try:
        async with httpx.AsyncClient(transport=transport, timeout=10) as client:
            resp = await client.post(f"{CQHTTP_API}/{endpoint}", json=data, headers=headers)
            result = resp.json()
            if result.get("retcode") != 0:
                logger.error(f"go-cqhttp {endpoint} failed: {result}")
            return result
    except Exception as e:
        logger.error(f"go-cqhttp {endpoint} error: {e}")
        return None
