"""
店长 Agent 核心循环 — Ollama Tool Calling

流程: 用户消息 → LLM(+tools) → [tool_call → 执行 → 回传]* → 最终回复
"""

import json
import logging
from dataclasses import dataclass, field

import httpx

from config import OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT, MAX_TOOL_ROUNDS, MAX_HISTORY_TURNS
from prompts import SYSTEM_PROMPT
from tools import TOOL_DEFS, TOOL_EXECUTORS

logger = logging.getLogger("agent")


@dataclass
class Session:
    """一个对话会话，维护消息历史"""
    session_id: str
    messages: list = field(default_factory=list)

    def __post_init__(self):
        self.messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    def add_user(self, content: str):
        self.messages.append({"role": "user", "content": content})
        self._trim()

    def add_assistant(self, content: str):
        self.messages.append({"role": "assistant", "content": content})

    def add_tool_call(self, tool_calls: list):
        """添加 assistant 的 tool_call 消息"""
        self.messages.append({"role": "assistant", "content": "", "tool_calls": tool_calls})

    def add_tool_result(self, tool_call_id: str, name: str, result: str):
        """添加 tool 执行结果"""
        self.messages.append({
            "role": "tool",
            "content": result,
        })

    def _trim(self):
        """保留 system + 最近 N 轮对话"""
        system = self.messages[0]
        rest = self.messages[1:]
        max_msgs = MAX_HISTORY_TURNS * 2  # 每轮约 user + assistant
        if len(rest) > max_msgs:
            self.messages = [system] + rest[-max_msgs:]


class ShopkeeperAgent:
    """店长 AI 助手 Agent"""

    def __init__(self):
        self.sessions: dict[str, Session] = {}

    def get_session(self, session_id: str) -> Session:
        if session_id not in self.sessions:
            self.sessions[session_id] = Session(session_id=session_id)
        return self.sessions[session_id]

    async def chat(self, session_id: str, user_message: str) -> str:
        """
        处理一条用户消息，返回最终回复文本。
        内部自动执行 tool calling 循环。
        """
        session = self.get_session(session_id)
        session.add_user(user_message)

        for round_idx in range(MAX_TOOL_ROUNDS):
            # 调用 Ollama
            response = await self._call_ollama(session.messages)

            # 检查是否有 tool calls
            tool_calls = response.get("message", {}).get("tool_calls")

            if not tool_calls:
                # 没有 tool call，返回文本回复
                content = response.get("message", {}).get("content", "")
                session.add_assistant(content)
                return content

            # 有 tool calls → 执行并继续
            logger.info(f"Round {round_idx + 1}: {len(tool_calls)} tool calls")
            session.add_tool_call(tool_calls)

            for tc in tool_calls:
                func_name = tc["function"]["name"]
                arguments = tc["function"].get("arguments", {})

                # 如果 arguments 是字符串，解析为 dict
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except json.JSONDecodeError:
                        arguments = {}

                logger.info(f"  → {func_name}({arguments})")

                # 执行工具
                executor = TOOL_EXECUTORS.get(func_name)
                if executor:
                    try:
                        result = await executor(**arguments)
                        result_str = json.dumps(result, ensure_ascii=False)
                    except Exception as e:
                        logger.error(f"Tool {func_name} error: {e}")
                        result_str = json.dumps({"error": str(e)}, ensure_ascii=False)
                else:
                    result_str = json.dumps({"error": f"未知工具: {func_name}"}, ensure_ascii=False)

                session.add_tool_result(
                    tool_call_id=tc.get("id", func_name),
                    name=func_name,
                    result=result_str,
                )

        # 超过最大轮次
        return "抱歉，处理过程过于复杂，请简化您的问题再试。"

    async def _call_ollama(self, messages: list) -> dict:
        """调用 Ollama Chat API（带 tools）"""
        payload = {
            "model": OLLAMA_MODEL,
            "messages": messages,
            "tools": TOOL_DEFS,
            "stream": False,
        }

        timeout = httpx.Timeout(connect=10, read=OLLAMA_TIMEOUT, write=10, pool=10)
        transport = httpx.AsyncHTTPTransport()
        async with httpx.AsyncClient(transport=transport, timeout=timeout) as client:
            resp = await client.post(
                f"{OLLAMA_BASE_URL}/api/chat",
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()


# 全局单例
agent = ShopkeeperAgent()
