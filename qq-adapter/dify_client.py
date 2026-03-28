"""Dify Chat API 客户端 — 管理会话映射，转发消息"""

import time
import logging

import httpx

from config import DIFY_API_URL, DIFY_API_KEY, SESSION_TIMEOUT

logger = logging.getLogger("dify")


class DifyClient:
    """管理 QQ 用户 → Dify conversation_id 映射"""

    def __init__(self):
        # {qq_user_id: {"conversation_id": "xxx", "last_active": timestamp}}
        self.sessions: dict[str, dict] = {}

    def _get_conversation_id(self, user_id: str) -> str | None:
        """获取用户的 conversation_id，过期则清除"""
        session = self.sessions.get(user_id)
        if not session:
            return None
        if time.time() - session["last_active"] > SESSION_TIMEOUT:
            del self.sessions[user_id]
            return None
        return session["conversation_id"]

    def _update_session(self, user_id: str, conversation_id: str):
        self.sessions[user_id] = {
            "conversation_id": conversation_id,
            "last_active": time.time(),
        }

    async def chat(self, user_id: str, message: str, machine_id: str = "") -> str:
        """
        发送消息到 Dify，返回回复文本。
        自动维护多轮对话的 conversation_id。
        """
        conversation_id = self._get_conversation_id(user_id)

        payload = {
            "inputs": {
                "machine_id": machine_id,
                "card_id": user_id,
                "username": user_id,
            },
            "query": message,
            "response_mode": "blocking",
            "user": f"qq_{user_id}",
        }

        if conversation_id:
            payload["conversation_id"] = conversation_id

        headers = {
            "Authorization": f"Bearer {DIFY_API_KEY}",
            "Content-Type": "application/json",
        }

        transport = httpx.AsyncHTTPTransport()
        timeout = httpx.Timeout(connect=10, read=120, write=10, pool=10)

        try:
            async with httpx.AsyncClient(transport=transport, timeout=timeout) as client:
                resp = await client.post(DIFY_API_URL, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()

            # 更新会话
            new_conv_id = data.get("conversation_id", "")
            if new_conv_id:
                self._update_session(user_id, new_conv_id)

            answer = data.get("answer", "").strip()
            return answer if answer else "抱歉，我没有理解你的意思，可以换个方式问我吗？"

        except httpx.TimeoutException:
            logger.error(f"Dify timeout for user {user_id}")
            return "思考超时了，请稍后再试～"
        except Exception as e:
            logger.error(f"Dify error for user {user_id}: {e}")
            return "服务暂时不可用，请稍后再试～"


# 全局单例
dify = DifyClient()
