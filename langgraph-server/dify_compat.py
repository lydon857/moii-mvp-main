"""
8PClaw v8 — Dify API 兼容层
模拟 Dify 的 /v1/chat-messages 接口格式，让 webapp-conversation 无需改动
支持 blocking 和 streaming 两种 response_mode
"""

from __future__ import annotations

import json
import time
import uuid
from typing import AsyncGenerator

from langchain_core.messages import HumanMessage

from graph import compiled_graph
from state import AgentState
from conversation_store import save_message, learn_from_session, get_pool, close_pool


def _make_id() -> str:
    return uuid.uuid4().hex[:24]


async def handle_chat_blocking(
    query: str,
    conversation_id: str,
    user: str,
    inputs: dict | None = None,
) -> dict:
    """同步（blocking）模式：等待完整结果后一次性返回"""

    inputs = inputs or {}
    paper_id = inputs.get("card_id", inputs.get("paper_id", ""))
    session_id = inputs.get("session_id")
    if isinstance(session_id, str) and session_id.isdigit():
        session_id = int(session_id)
    elif not isinstance(session_id, int):
        session_id = None

    state = _build_initial_state(query, conversation_id, user, inputs)
    result = await compiled_graph.ainvoke(state)
    answer = result.get("response", "抱歉，我没理解你的意思，能再说一次吗？")
    intent = result.get("intent", "")
    tools_used = []
    for tr in result.get("tool_results", []):
        if tr.get("tool"):
            tools_used.append(tr["tool"])

    # ── 持久化对话消息 ──
    if paper_id and session_id:
        try:
            await save_message(session_id, paper_id, "human", query, intent=intent)
            await save_message(session_id, paper_id, "ai", answer, intent=intent, tools_called=tools_used)
        except Exception:
            pass  # 持久化失败不影响回复

    conv_id = conversation_id or _make_id()

    return {
        "event": "message",
        "message_id": _make_id(),
        "conversation_id": conv_id,
        "mode": "chat",
        "answer": answer,
        "metadata": {
            "usage": {},
            "retriever_resources": [],
            "intent": intent,
        },
        "created_at": int(time.time()),
    }


async def handle_chat_streaming(
    query: str,
    conversation_id: str,
    user: str,
    inputs: dict | None = None,
) -> AsyncGenerator[str, None]:
    """
    流式（streaming）模式：模拟 Dify 的 SSE 事件格式。
    由于多 Agent 架构中 LLM 调用分散在各子 Agent 内部，
    采用"先完整执行，再分块推送"的方式模拟流式输出。
    """

    conv_id = conversation_id or _make_id()
    msg_id = _make_id()
    task_id = _make_id()

    # ── 执行图（完整执行） ──
    state = _build_initial_state(query, conv_id, user, inputs)
    result = await compiled_graph.ainvoke(state)
    answer = result.get("response", "抱歉，我没理解你的意思，能再说一次吗？")

    # ── 模拟流式推送：按句子/标点拆分 ──
    chunks = _split_into_chunks(answer)

    for chunk in chunks:
        yield _sse_event("message", {
            "event": "message",
            "message_id": msg_id,
            "conversation_id": conv_id,
            "task_id": task_id,
            "answer": chunk,
            "created_at": int(time.time()),
        })

    # ── message_end ──
    yield _sse_event("message_end", {
        "event": "message_end",
        "message_id": msg_id,
        "conversation_id": conv_id,
        "task_id": task_id,
        "metadata": {
            "usage": {},
            "retriever_resources": [],
        },
    })


def _split_into_chunks(text: str, max_chunk: int = 20) -> list[str]:
    """将回复文本拆分成小块，模拟流式输出"""
    if not text:
        return [""]
    chunks = []
    current = ""
    for char in text:
        current += char
        # 在标点或达到最大长度时切分
        if char in "。！？\n，；、" or len(current) >= max_chunk:
            chunks.append(current)
            current = ""
    if current:
        chunks.append(current)
    return chunks


def _build_initial_state(
    query: str,
    conversation_id: str,
    user: str,
    inputs: dict | None = None,
) -> dict:
    """从请求参数构建 LangGraph 初始状态"""
    inputs = inputs or {}
    return {
        "messages": [HumanMessage(content=query)],
        "card_id": inputs.get("card_id", ""),
        "machine_id": inputs.get("machine_id", ""),
        "user_id": inputs.get("user_id", user or ""),
        "store_id": inputs.get("store_id", ""),
    }


def _sse_event(event_type: str, data: dict) -> str:
    """格式化为 SSE 事件字符串"""
    return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
