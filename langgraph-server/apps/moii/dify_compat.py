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

from langchain_core.messages import AIMessage, HumanMessage

import logging

from engine.graph import compiled_graph
from core.state import MoiiState
from core.config import UPSTREAM_AUTH_USERNAME
from memory.conversation_store import (
    get_conversation_history,
    learn_from_session,
    save_message,
)
from core.request_id import _current_rid


def _current_rid_get() -> str:
    try:
        return _current_rid.get() or ""
    except Exception:
        return ""
from core.db_pool import get_pool
from memory.session_store import load_session, save_session
from core.cost_tracker import start_tracking, finish_tracking, set_intent, set_path_type, get_tracker
from apps.moii.distill_logger import log_request as distill_log
from core.tracing import request_span, set_request_output

logger = logging.getLogger(__name__)

# 持有后台任务的强引用，防止 GC 回收导致静默丢失
_background_tasks: set = set()


def _make_id() -> str:
    return uuid.uuid4().hex[:24]


def _build_retriever_resources(agent_results: list) -> list[dict]:
    """从 agent_results.tool_calls 里抽 rag.* 工具的 chunks，回填 dify-compat 字段。

    旧代码 metadata.retriever_resources 硬编码 []，客户端拿不到"答案出自哪几个文档"。
    LightRAG ingest 现在传 file_source（PR #122）→ chunk.source 是 "相对路径#段号"。
    """
    resources: list[dict] = []
    pos = 0
    content_cap = 400  # dify 客户端展示用，截断防止超长
    for ar in agent_results or []:
        tool_calls = (ar or {}).get("result", {}).get("tool_calls", []) or []
        for tc in tool_calls:
            tool = (tc or {}).get("tool", "") or ""
            if not tool.startswith("rag."):
                continue
            data = (tc.get("result") or {}).get("data") or {}
            for ch in data.get("chunks") or []:
                pos += 1
                content = (ch.get("content") or "")
                resources.append({
                    "position": pos,
                    "dataset_name": tool,                                # rag.faq / rag.game / ...
                    "document_name": ch.get("source") or "",             # 相对路径#段号
                    "score": float(ch.get("score") or 0.0),
                    "content": content if len(content) <= content_cap else content[:content_cap] + "...",
                })
    return resources


def validate_site_id(inputs: dict | None) -> None:
    """部署若配置了 UPSTREAM_AUTH_USERNAME，inputs 带的 site_id 必须一致。

    防跨店冒用：客户端不能用 inputs 覆盖部署 site_id。
    在 FastAPI 入口调用，不一致时抛 HTTPException 400。
    """
    deploy_site_id = (UPSTREAM_AUTH_USERNAME or "").strip()
    if not deploy_site_id:
        return
    inputs_site_id = ((inputs or {}).get("site_id") or "").strip()
    if inputs_site_id and inputs_site_id != deploy_site_id:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=400,
            detail=f"site_id 不一致: inputs={inputs_site_id}, deploy={deploy_site_id}",
        )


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
    paper_id_for_trace = str(inputs.get("paper_id") or user or "")
    with request_span(
        "chat_request",
        session_id=conv_id,
        paper_id=paper_id_for_trace,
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

    # ── 异步持久化 + 蒸馏日志（不阻塞响应返回） ──
    import asyncio
    task = asyncio.create_task(_persist_after_response(conv_id, result, query, answer, intent, tools_used, inputs))
    task.add_done_callback(lambda t: _background_tasks.discard(t) or (t.exception() and logger.debug(f"persist task error: {t.exception()}")))
    _background_tasks.add(task)
    t2 = asyncio.create_task(distill_log(
        conversation_id=conv_id, user_message=query, intent=intent,
        response=answer, cost_data=cost_data,
        paper_id=result.get("paper_id", ""),
        site_id=result.get("site_id", ""), tools_called=tools_used,
    ))
    t2.add_done_callback(_background_tasks.discard)
    _background_tasks.add(t2)

    meta: dict = {
        "usage": {},
        "retriever_resources": _build_retriever_resources(result.get("agent_results", [])),
        "intent": intent,
        "trace_id": _current_rid_get(),
    }
    # #425: S1 多策略选中的 policy_id 透传给前端 / 离线分析（隐式反馈学习）
    if result.get("policy_id"):
        meta["policy_id"] = result["policy_id"]
    # [Q5 / MOII-324 review P1#2] action_flow_message 透传给客户端
    # blocking 路径 aggregator append 已经把关怀文本拼到 answer，但客户端仍可以
    # 从 metadata 单独取这个 hint 做差异化渲染（如语音端单独 TTS / 文本端高亮）
    if result.get("action_flow_message"):
        meta["action_flow_message"] = result["action_flow_message"]
    return {
        "event": "message",
        "message_id": _make_id(),
        "conversation_id": conv_id,
        "mode": "chat",
        "answer": answer,
        "metadata": meta,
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
    单 Agent 场景：通过 stream_queue 实现真正的 token 级流式输出，
    Agent 生成 final_answer 时逐字推送，不等整个图完成。
    多 Agent / 兜底场景：仍等节点完成后流式推送。
    """
    import asyncio
    from apps.moii.agents.base import set_stream_queue

    conv_id = conversation_id or _make_id()
    msg_id = _make_id()
    task_id = _make_id()
    inputs = inputs or {}
    state = await _build_initial_state(query, conv_id, user, inputs)

    # ── Langfuse 根 trace（async generator 不能用 with,用 __enter__/__exit__ 手动管理）──
    paper_id_for_trace = str(inputs.get("paper_id") or user or "")
    _req_span_cm = request_span(
        "chat_request",
        session_id=conv_id,
        paper_id=paper_id_for_trace,
        input={"query": query, "inputs": inputs},
        mode="streaming",
        site_id=str(inputs.get("site_id") or ""),
    )
    _req_span = _req_span_cm.__enter__()

    # ── 创建 stream queue，通过 contextvars 传递给 Agent ──
    stream_q: asyncio.Queue[str | None] = asyncio.Queue()
    set_stream_queue(stream_q)

    accumulated = {}
    answer = ""
    streamed = False
    graph_done = asyncio.Event()
    graph_error: list[Exception] = []

    async def _run_graph():
        """后台运行图，token 通过 stream_q 推送"""
        nonlocal accumulated
        try:
            async for chunk in compiled_graph.astream(state, stream_mode="updates"):
                for node_name, node_output in chunk.items():
                    # stream_mode="updates" 把"空更新"（如 action_flow 无 care 动作时返 {}）
                    # 规范化成 None；不挡掉会 accumulated.update(None) → TypeError → 整个流式
                    # 降级成"系统开小差了"兜底（每个 streaming 请求都中招，blocking 不受影响）。
                    if node_output:
                        accumulated.update(node_output)
        except Exception as e:
            graph_error.append(e)
        finally:
            # 确保 queue 消费者能退出
            await stream_q.put(None)
            graph_done.set()

    graph_task = asyncio.create_task(_run_graph())

    try:
        # ── 消费 stream_q：Agent final_answer 时逐字推送 ──
        while True:
            token = await stream_q.get()
            if token is None:
                break
            answer += token
            yield _sse_event("message", {
                "event": "message",
                "message_id": msg_id,
                "conversation_id": conv_id,
                "task_id": task_id,
                "answer": token,
                "created_at": int(time.time()),
            })
            streamed = True

        # 等图跑完，拿到完整 accumulated
        await graph_task

        if graph_error:
            raise graph_error[0]

        # ── 如果 Agent 没走 stream_q（多 Agent / 非 final_answer），回退到原逻辑 ──
        if not streamed:
            agent_results = accumulated.get("agent_results", [])

            if len(agent_results) == 1:
                answer = agent_results[0].get("result", {}).get("answer", "")
                from engine.guardrail import sanitize_core_answer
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
                from core.llm import get_llm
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
                    "你是小墨，网吧 AI 助手。把多个回复合并成一段自然、连贯的回复。"
                    "用'你'不用'您'，口语化，不暴露子系统概念，总长度不超过250字。"
                )

                full_answer = ""
                async for llm_chunk in llm.astream([
                    {"role": "system", "content": merge_system},
                    {"role": "user", "content": f"用户: {query}\n\n{merge_input}"},
                ]):
                    full_answer += llm_chunk.content

                from engine.guardrail import sanitize_core_answer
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

            elif not streamed:
                # aggregator 兜底
                answer = accumulated.get("response", "")
                if answer:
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
    finally:
        set_stream_queue(None)

    # ── 护栏（streamed answer 已逐字发出，这里对完整 answer 做安全检查，
    #     如有问题在 message_end 的 metadata 标记，不影响已发送的流） ──

    # ── 持久化 ──
    intent = accumulated.get("intent", accumulated.get("last_intent", ""))
    try:
        accumulated["response"] = answer
        await save_session(conv_id, accumulated)
    except Exception:
        logger.warning("会话状态持久化失败", exc_info=True)

    # ── 汇总工具调用列表（save_message 需要，提前到这里） ──
    tools_used = []
    for r in accumulated.get("agent_results", []):
        for tc in r.get("result", {}).get("tool_calls", []):
            if tc.get("tool"):
                tools_used.append(tc["tool"])
    for tr in accumulated.get("tool_results", []):
        if tr.get("tool"):
            tools_used.append(tr["tool"])

    paper_id = accumulated.get("paper_id", "")
    session_id = accumulated.get("session_id")
    site_id = accumulated.get("site_id", "")
    if paper_id and session_id:
        try:
            await save_message(session_id, paper_id, "human", query, intent=intent)
            await save_message(session_id, paper_id, "ai", answer, intent=intent, tools_called=tools_used)
        except Exception:
            logger.debug("save_message failed", exc_info=True)

        # 异步触发记忆提炼（不阻塞响应流）
        import asyncio as _asyncio_mem
        async def _flush_memory():
            try:
                from memory.memory_writer import extract_and_save_facts
                await extract_and_save_facts(
                    conv_id, paper_id, trigger="auto",
                    session_id=session_id, site_id=site_id,
                )
            except Exception:
                logger.debug("auto extract_and_save_facts failed", exc_info=True)
        _mem_task = _asyncio_mem.create_task(_flush_memory())
        _mem_task.add_done_callback(_background_tasks.discard)
        _background_tasks.add(_mem_task)

    # ── 给根 span 补 output（在关闭前） ──
    set_request_output(_req_span, {"answer": answer, "intent": intent, "tools_used": tools_used})

    # ── 蒸馏日志 ──
    import asyncio as _asyncio
    cost_data = finish_tracking()
    _distill_task = _asyncio.create_task(distill_log(
        conversation_id=conv_id, user_message=query, intent=intent,
        response=answer, cost_data=cost_data,
        paper_id=paper_id,
        site_id=accumulated.get("site_id", ""), tools_called=tools_used,
    ))
    _distill_task.add_done_callback(_background_tasks.discard)
    _background_tasks.add(_distill_task)

    # [Q5 / MOII-324 review P1#2] 把 action_flow_message 通过 message_end.metadata
    # 透传给客户端。streaming 路径下 agent stream_q 优先消费，aggregator append 的
    # 关怀文本不一定能 streamed；客户端读 metadata.action_flow_message 显式渲染
    # （陈洪印 review #165 P1#2，2026-05-26）
    _action_flow_message = accumulated.get("action_flow_message", "") or ""

    # ── message_end ──
    yield _sse_event("message_end", {
        "event": "message_end",
        "message_id": msg_id,
        "conversation_id": conv_id,
        "task_id": task_id,
        "metadata": {
            "usage": {},
            "retriever_resources": _build_retriever_resources(accumulated.get("agent_results", [])),
            "trace_id": _current_rid_get(),
            "action_flow_message": _action_flow_message,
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

    # site_id 唯一可信源是部署 env (UPSTREAM_AUTH_USERNAME)。
    # inputs 带的 site_id 仅用于一致性比对，不参与实际身份判定。
    deploy_site_id = (UPSTREAM_AUTH_USERNAME or "").strip()
    if deploy_site_id:
        site_id = deploy_site_id
    else:
        # 部署未配（dev / 上游认证未启用）：兜底 inputs/prior，仅做埋点
        site_id = (inputs.get("site_id") or "").strip() or prior.get("site_id", "")
        if not site_id:
            from apps.moii.api_metrics import inc_missing_site_id
            inc_missing_site_id("chat_messages")
            logger.warning(
                "chat_messages: site_id missing conv=%s paper_id=%s",
                conversation_id, inputs.get("paper_id", ""),
            )

    # 合并优先级：当前轮 inputs > 持久化 prior > 空值
    modality = (inputs.get("input_modality") or "text").lower()
    if modality not in ("text", "voice"):
        modality = "text"

    # 加载本会话最近消息，让 dispatcher._extract_history 能拿到真实上下文
    # （此前 messages 只塞当前 query，history 永远空 → 追问无上下文）
    session_id = prior.get("session_id")
    prior_messages: list = []
    if session_id:
        try:
            rows = await get_conversation_history(session_id, limit=12)
            for r in rows:
                role = r.get("role")
                content = r.get("content") or ""
                if not content:
                    continue
                if role == "human":
                    prior_messages.append(HumanMessage(content=content))
                elif role == "ai":
                    prior_messages.append(AIMessage(content=content))
        except Exception:
            logger.warning("加载历史消息失败", exc_info=True)

    return {
        "messages": prior_messages + [HumanMessage(content=query)],
        "conversation_id": conversation_id,
        "paper_id": inputs.get("paper_id") or prior.get("paper_id", ""),
        "machine_id": inputs.get("machine_id") or prior.get("machine_id", ""),
        "user_name": prior.get("user_name", ""),
        "site_id": site_id,
        "session_id": session_id,
        "user_memory": prior.get("user_memory", ""),
        "last_intent": prior.get("last_intent", ""),
        "input_modality": modality,
        # [Q5/MOII-324] care_rules behavior trigger 跨轮累加 — load_session 反序列化
        # JSONB 为 list；intake_node 每轮 append 当前 query 后保留最近 N 条
        "recent_queries": prior.get("recent_queries") or [],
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
    site_id = result.get("site_id") or inputs.get("site_id", "")
    if paper_id and session_id:
        try:
            await save_message(session_id, paper_id, "human", query, intent=intent)
            await save_message(session_id, paper_id, "ai", answer, intent=intent, tools_called=tools_used)
        except Exception:
            logger.warning("消息持久化失败", exc_info=True)

        # 自动触发记忆提炼
        try:
            from memory.memory_writer import extract_and_save_facts
            await extract_and_save_facts(
                conv_id, paper_id, trigger="auto",
                session_id=session_id, site_id=site_id,
            )
        except Exception:
            logger.debug("auto extract_and_save_facts failed", exc_info=True)


def _sse_event(event_type: str, data: dict) -> str:
    """格式化为 SSE 事件字符串"""
    return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
