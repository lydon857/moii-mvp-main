"""Dify Chat API 客户端"""

import requests

from config import DIFY_API_URL, DIFY_API_KEY, ROBOT_USER_ID


class ChatSession:
    """管理单个对话会话（保持 conversation_id 实现多轮）"""

    def __init__(self, user_id=None):
        self.user_id = user_id or ROBOT_USER_ID
        self.conversation_id = None

    def send(self, text: str, inputs: dict = None) -> str:
        """
        发送消息到 Dify，返回 AI 回复文本。
        自动维护 conversation_id 实现多轮对话。
        """
        if not DIFY_API_KEY:
            return f"[模拟回复] 你说的是：「{text}」。DIFY_API_KEY 未设置，跳过真实调用。"

        headers = {
            "Authorization": f"Bearer {DIFY_API_KEY}",
            "Content-Type": "application/json",
        }

        payload = {
            "inputs": inputs or {},
            "query": text,
            "response_mode": "blocking",
            "user": self.user_id,
        }

        if self.conversation_id:
            payload["conversation_id"] = self.conversation_id

        try:
            resp = requests.post(DIFY_API_URL, headers=headers, json=payload, timeout=60)
            resp.raise_for_status()
            data = resp.json()

            self.conversation_id = data.get("conversation_id", self.conversation_id)
            answer = data.get("answer", "")
            return answer
        except requests.RequestException as e:
            return f"[网络错误] {e}"

    def reset(self):
        """重置会话（开始新对话）"""
        self.conversation_id = None
