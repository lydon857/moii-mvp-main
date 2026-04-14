"""
MOOI v8 — Dify API 兼容层
模拟 Dify 的 /v1/chat-messages 接口格式，让 webapp-conversation 无需改动
支持 blocking 和 streaming 两种 response_mode
"""

from __future__ import annotations

import json
import time
import uuid
from typing import AsyncGenerator

from langchain_core.messages import HumanMessage

import logging

from graph import compiled_graph
from state import AgentState
from conversation_store import save_message, learn_from_session
from request_id import _current_rid


def _current_rid_get() -> str:
    try:
        return _current_rid.get() or ""
    except Exception:
        return ""
from db_pool import get_pool
from session_store import load_session, save_session
from cost_tracker import start_tracking, finish_tracking, set_intent, set_path_type, get_tracker
from tracing import request_span, set_request_output

logger = logging.getLogger(__name__)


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
    conv_id = conversation_id or _make_id()
    start_tracking(conv_id)
    state = await _build_initial_state(query, conv_id, user, inputs)
    _uid_for_trace = str(inputs.get("user_id") or user or inputs.get("paper_id") or "")
    with request_span(
        "chat_request",
        session_id=conv_id,
        user_id=_uid_for_trace,
        input={"query": query, "inputs": inputs},
        mode="blocking",
        site_id=str(inputs.get("site_id") or ""),
    ) as _req_span:
        result = await compiled_graph.ainvoke(state)
        answer = result.get("response", "抱歉，我没理解你的意思，能再说一次吗？")
        intent = result.get("intent", "")
        tools_used = []
        for tr in result.get("tool_results", []):
            if tr.get("tool"):
                tools_used.append(tr["tool"])
        set_request_output(_req_span, {"answer": answer, "intent": intent, "tools_used": tools_used})

    # ── 成本追踪（langgraph 节点 copy_context 导致子上下文 set 不回传，这里从 result 回填） ──
    tracker = get_tracker()
    if tracker:
        if intent and not tracker.intent:
            tracker.intent = intent
        if result.get("path_type") and not tracker.path_type:
            tracker.path_type = result["path_type"]
    cost_data = finish_tracking()

    # ── 异步持久化（不阻塞响应返回） ──
    import asyncio
    task = asyncio.create_task(_persist_after_response(conv_id, result, query, answer, intent, tools_used, inputs))
    task.add_done_callback(lambda t: t.exception() and logger.debug(f"persist task error: {t.exception()}"))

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
            "trace_id": _current_rid_get(),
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
    流式（streaming）模式：Dify SSE 格式。
    用 astream(stream_mode="updates") 拿到 dispatcher 输出后立即推流，
    不等 aggregator 的 LLM 调用完成。
    """

    conv_id = conversation_id or _make_id()
    msg_id = _make_id()
    task_id = _make_id()
    inputs = inputs or {}
    state = await _build_initial_state(query, conv_id, user, inputs)

    # ── Langfuse 根 trace（async generator 不能用 with,用 __enter__/__exit__ 手动管理）──
    _uid_for_trace = str(inputs.get("user_id") or user or inputs.get("paper_id") or "")
    _req_span_cm = request_span(
        "chat_request",
        session_id=conv_id,
        user_id=_uid_for_trace,
        input={"query": query, "inputs": inputs},
        mode="streaming",
        site_id=str(inputs.get("site_id") or ""),
    )
    _req_span = _req_span_cm.__enter__()

    # ── 流式执行图，逐节点拿结果 ──
    accumulated = {}
    answer = ""
    streamed = False

    try:
        async for chunk in compiled_graph.astream(state, stream_mode="updates"):
            for node_name, node_output in chunk.items():
                accumulated.update(node_output)

                if node_name == "dispatcher":
                    # dispatcher 完成 = 所有 Agent 执行完毕
                    # 拦截 agent_results，流式推送前过护栏
                    agent_results = node_output.get("agent_results", [])

                    if len(agent_results) == 1:
                        # 单 Agent → answer 过护栏后逐字推送
                        answer = agent_results[0].get("result", {}).get("answer", "")
                        # ── 流式护栏：检查危险声称 ──
                        from guardrail import sanitize_core_answer
                        answer = sanitize_core_answer(answer)
                        for char in answer:
                            yield _sse_event("message", {
                                "event": "message",
                                "message_id": msg_id,
                                "conversation_id": conv_id,
                                "task_id": task_id,
                                "answer": char,
                                "created_at": int(time.time()),
                            })
                        streamed = True

                    elif len(agent_results) > 1:
                        # 多 Agent → 用 llm.astream() 流式融合
                        from llm import get_llm
                        llm = await get_llm()
                        user_memory = accumulated.get("user_memory", "")
                        parts = []
                        for r in agent_results:
                            ans = r.get("result", {}).get("answer", "")
                            if ans:
                                parts.append(f"[{r.get('intent', '')}子系统回复]: {ans}")
                        merge_input = "\n\n".join(parts)
                        if user_memory:
                            merge_input = f"[用户画像]: {user_memory}\n\n" + merge_input

                        merge_system = (
                            "你是小八，墨一(MOOI)网吧的AI助手。把多个回复合并成一段自然、连贯的回复。"
                            "用'你'不用'您'，口语化，不暴露子系统概念，总长度不超过250字。"
                        )

                        # 先完整生成，再过护栏，再流式推送（与单 Agent 路径一致）
                        full_answer = ""
                        async for llm_chunk in llm.astream([
                            {"role": "system", "content": merge_system},
                            {"role": "user", "content": f"用户: {query}\n\n{merge_input}"},
                        ]):
                            full_answer += llm_chunk.content

                        from guardrail import sanitize_core_answer
                        answer = sanitize_core_answer(full_answer)

                        for char in answer:
                            yield _sse_event("message", {
                                "event": "message",
                                "message_id": msg_id,
                                "conversation_id": conv_id,
                                "task_id": task_id,
                                "answer": char,
                                "created_at": int(time.time()),
                            })
                        streamed = True

                elif node_name == "aggregator" and not streamed:
                    # 兜底：如果上面没成功流式，用 aggregator 的结果
                    answer = node_output.get("response", "")
                    for char in answer:
                        yield _sse_event("message", {
                            "event": "message",
                            "message_id": msg_id,
                            "conversation_id": conv_id,
                            "task_id": task_id,
                            "answer": char,
                            "created_at": int(time.time()),
                        })
                    streamed = True

    except Exception as e:
        logger.error(f"流式执行失败: {e}", exc_info=True)
        if not streamed:
            answer = "系统开小差了，你去前台问一下吧"
            yield _sse_event("message", {
                "event": "message",
                "message_id": msg_id,
                "conversation_id": conv_id,
                "task_id": task_id,
                "answer": answer,
                "created_at": int(time.time()),
            })

    # ── 持久化 ──
    intent = accumulated.get("intent", accumulated.get("last_intent", ""))
    try:
        accumulated["response"] = answer
        await save_session(conv_id, accumulated)
    except Exception:
        logger.warning("会话状态持久化失败", exc_info=True)

    paper_id = accumulated.get("paper_id", "")
    session_id = accumulated.get("session_id")
    if paper_id and session_id:
        try:
            await save_message(session_id, paper_id, "human", query, intent=intent)
            await save_message(session_id, paper_id, "ai", answer, intent=intent)
        except Exception:
            logger.debug("save_message failed", exc_info=True)

    # ── 给根 span 补 output（在关闭前） ──
    tools_used = []
    for tr in accumulated.get("tool_results", []):
        if tr.get("tool"):
            tools_used.append(tr["tool"])
    set_request_output(_req_span, {"answer": answer, "intent": intent, "tools_used": tools_used})

    # ── message_end ──
    yield _sse_event("message_end", {
        "event": "message_end",
        "message_id": msg_id,
        "conversation_id": conv_id,
        "task_id": task_id,
        "metadata": {
            "usage": {},
            "retriever_resources": [],
            "trace_id": _current_rid_get(),
        },
    })

    # ── 关闭根 span ──
    try:
        _req_span_cm.__exit__(None, None, None)
    except Exception:
        logger.debug("request_span exit failed", exc_info=True)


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


async def _build_initial_state(
    query: str,
    conversation_id: str,
    user: str,
    inputs: dict | None = None,
) -> dict:
    """从请求参数 + 持久化状态构建 LangGraph 初始状态"""
    inputs = inputs or {}

    # 加载上一轮的持久化状态
    prior = {}
    if conversation_id:
        try:
            prior = await load_session(conversation_id) or {}
        except Exception:
            logger.warning("加载会话状态失败", exc_info=True)

    # 合并优先级：当前轮 inputs > 持久化 prior > 空值
    return {
        "messages": [HumanMessage(content=query)],
        "paper_id": inputs.get("paper_id") or prior.get("paper_id", ""),
        "machine_id": inputs.get("machine_id") or prior.get("machine_id", ""),
        "user_id": inputs.get("user_id") or prior.get("user_id", user or ""),
        "user_name": prior.get("user_name", ""),
        "site_id": inputs.get("site_id") or prior.get("site_id", ""),
        "session_id": prior.get("session_id"),
        "user_memory": prior.get("user_memory", ""),
        "last_intent": prior.get("last_intent", ""),
    }


async def _persist_after_response(
    conv_id: str, result: dict, query: str, answer: str,
    intent: str, tools_used: list, inputs: dict,
):
    """异步持久化：不阻塞响应返回"""
    try:
        await save_session(conv_id, result)
    except Exception:
        logger.warning("会话状态持久化失败", exc_info=True)

    paper_id = result.get("paper_id") or inputs.get("paper_id", "")
    session_id = result.get("session_id")
    if paper_id and session_id:
        try:
            await save_message(session_id, paper_id, "human", query, intent=intent)
            await save_message(session_id, paper_id, "ai", answer, intent=intent, tools_called=tools_used)
        except Exception:
            logger.warning("消息持久化失败", exc_info=True)


def _sse_event(event_type: str, data: dict) -> str:
    """格式化为 SSE 事件字符串"""
    return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
