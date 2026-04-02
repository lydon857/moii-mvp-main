"""后端客户端 — 支持 Dify 和 agent-shopkeeper 两种模式"""

import time
import logging

import httpx

from config import (
    BACKEND_MODE, DIFY_API_URL, DIFY_API_KEY,
    AGENT_API_URL, SESSION_TIMEOUT,
)

logger = logging.getLogger("backend")


class BackendClient:
    """管理 QQ 用户会话，转发消息到后端"""

    def __init__(self, dify_api_key: str = ""):
        self.sessions: dict[str, dict] = {}
        self._dify_api_key = dify_api_key or DIFY_API_KEY
        logger.info(f"Backend mode: {BACKEND_MODE}")

    def _get_session(self, user_id: str) -> dict | None:
        session = self.sessions.get(user_id)
        if not session:
            return None
        if time.time() - session["last_active"] > SESSION_TIMEOUT:
            del self.sessions[user_id]
            return None
        return session

    def _update_session(self, user_id: str, **kwargs):
        if user_id not in self.sessions:
            self.sessions[user_id] = {"last_active": time.time()}
        self.sessions[user_id].update(kwargs, last_active=time.time())

    async def chat(self, user_id: str, message: str, machine_id: str = "") -> str:
        if BACKEND_MODE == "agent":
            return await self._chat_agent(user_id, message)
        else:
            return await self._chat_dify(user_id, message, machine_id)

    # ── Agent 模式（本地测试）─────────────────────────

    async def _chat_agent(self, user_id: str, message: str) -> str:
        """调用 agent-shopkeeper，不需要 Dify"""
        session = self._get_session(user_id)
        session_id = session["session_id"] if session else f"qq_{user_id}"

        payload = {
            "message": message,
            "session_id": session_id,
        }

        transport = httpx.AsyncHTTPTransport()
        timeout = httpx.Timeout(connect=10, read=120, write=10, pool=10)

        try:
            async with httpx.AsyncClient(transport=transport, timeout=timeout) as client:
                resp = await client.post(f"{AGENT_API_URL}/chat", json=payload)
                resp.raise_for_status()
                data = resp.json()

            self._update_session(user_id, session_id=data.get("session_id", session_id))
            return data.get("reply", "无回复")

        except httpx.TimeoutException:
            logger.error(f"Agent timeout for user {user_id}")
            return "思考超时了，请稍后再试～"
        except Exception as e:
            logger.error(f"Agent error for user {user_id}: {e}")
            return "AI 助手暂时不可用，请稍后再试～"

    # ── Dify 模式（生产）─────────────────────────────

    async def _chat_dify(self, user_id: str, message: str, machine_id: str = "") -> str:
        """调用 Dify Chat API"""
        session = self._get_session(user_id)
        conversation_id = session.get("conversation_id") if session else None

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
            "Authorization": f"Bearer {self._dify_api_key}",
            "Content-Type": "application/json",
        }

        transport = httpx.AsyncHTTPTransport()
        timeout = httpx.Timeout(connect=10, read=120, write=10, pool=10)

        try:
            async with httpx.AsyncClient(transport=transport, timeout=timeout) as client:
                resp = await client.post(DIFY_API_URL, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()

            new_conv_id = data.get("conversation_id", "")
            if new_conv_id:
                self._update_session(user_id, conversation_id=new_conv_id)

            answer = data.get("answer", "").strip()
            return answer if answer else "抱歉，我没有理解你的意思，可以换个方式问我吗？"

        except httpx.TimeoutException:
            logger.error(f"Dify timeout for user {user_id}")
            return "思考超时了，请稍后再试～"
        except Exception as e:
            logger.error(f"Dify error for user {user_id}: {e}")
            return "服务暂时不可用，请稍后再试～"


# 全局单例
dify = BackendClient()
