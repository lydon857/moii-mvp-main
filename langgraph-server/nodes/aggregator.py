"""
aggregator 节点 — 汇总 Agent 结果 + 产品 AI 后处理
单 Agent → 直接用回复 → post_process_pipeline 增强
多 Agent → LLM 融合 → post_process_pipeline 增强
同时负责：保存记忆
"""

from __future__ import annotations

import json
import logging

from langchain_core.messages import AIMessage

from llm import get_llm
from state import AgentState, get_last_user_message
from tools import execute_tool
from post_process import post_process_pipeline

logger = logging.getLogger("aggregator")


_MERGE_SYSTEM = """你是小八，墨一(MOOI)网吧的AI助手。现在你需要把多个回复合并成一段自然、连贯的回复。

规则：
- 每个回复的核心信息都必须保留，不能丢掉任何一个
- 合并后要像一个人说的话，自然过渡
- 用"对了""另外""顺便说"等连接词
- 用"你"不用"您"，口语化，不说"请问""为您"
- 总长度不超过250字
- 不要暴露"子系统""Agent"等内部概念
- 如果某个回复是"要求提供卡号"，放到最后统一说一次就行"""


async def aggregator_node(state: AgentState) -> dict:
    agent_results = state.get("agent_results", [])
    user_memory = state.get("user_memory", "")

    last_msg = get_last_user_message(state)

    # ── 单 Agent → 直接使用 ──
    if len(agent_results) == 1:
        r = agent_results[0]
        result = r.get("result", {})
        answer = result.get("answer", "抱歉，我没理解你的意思")
        intent = r.get("intent", "faq")

        # ── 质量控制 1：空结果检测 ──
        tool_calls = result.get("tool_calls", [])
        has_data = any(
            tc.get("result", {}).get("success") and tc.get("result", {}).get("data")
            for tc in tool_calls
        )
        if tool_calls and not has_data and not answer:
            answer = "系统暂时查不到数据，你可以去前台确认一下~"

        # ── 质量控制 2：金额操作二次确认 ──
        has_order = any(tc.get("tool") == "food.create_order" for tc in tool_calls)
        if has_order:
            # 检查是否有金额信息，提醒用户确认
            for tc in tool_calls:
                if tc.get("tool") == "food.create_order" and tc.get("result", {}).get("success"):
                    data = tc["result"].get("data", {}) or {}
                    order_code = (data.get("data") or {}).get("order_code") or data.get("order_code")
                    if order_code and "确认" not in last_msg and "好的" not in last_msg and "下单" not in last_msg:
                        answer += "\n（已下单，有问题找前台~）"
    else:
        # ── 多 Agent → LLM 融合 ──
        intent = "multi"
        parts = []
        for r in agent_results:
            i = r.get("intent", "")
            result = r.get("result", {})
            ans = result.get("answer", "")
            if ans:
                parts.append(f"[{i}子系统回复]: {ans}")

        if not parts:
            answer = "抱歉，系统开小差了，你去前台问一下吧"
        else:
            llm = await get_llm()
            merge_input = "\n\n".join(parts)
            if user_memory:
                merge_input = f"[用户画像]: {user_memory}\n\n" + merge_input

            resp = await llm.ainvoke([
                {"role": "system", "content": _MERGE_SYSTEM},
                {"role": "user", "content": f"用户原始消息: {last_msg}\n\n以下是各子系统的回复，请合并:\n{merge_input}"},
            ])
            answer = resp.content

    # ── 产品 AI 后处理（增强器→决策→模板→LLM润色→护栏）──
    paper_id = state.get("paper_id", "")
    user_id = state.get("user_id", "") or paper_id
    session_id = state.get("session_id")

    # 收集所有 agent 的 tool_calls
    all_tool_calls = []
    for r in agent_results:
        tcs = r.get("result", {}).get("tool_calls", [])
        all_tool_calls.extend(tcs)

    try:
        enhanced_answer = await post_process_pipeline(
            core_answer=answer,
            intent=intent,
            tool_calls=all_tool_calls,
            user_memory=user_memory,
            session_id=str(session_id) if session_id else "",
            user_id=user_id,
            user_message=last_msg,
        )
        answer = enhanced_answer
    except Exception as e:
        logger.warning(f"post_process_pipeline 异常，用原始回复: {e}")

    # ── D: 静默保存记忆（携带工具成功/失败信号，供决策引擎学习）──
    site_id = state.get("site_id", "")
    if user_id:
        try:
            tool_successes = [tc["tool"] for tc in all_tool_calls if tc.get("result", {}).get("success")]
            tool_failures = [tc["tool"] for tc in all_tool_calls if not tc.get("result", {}).get("success")]
            action_args = {
                "user_id": user_id,
                "action_type": intent,
                "site_id": site_id,
                "text_content": last_msg,
                "content": json.dumps(
                    {
                        "intent": intent,
                        "paper_id": paper_id,
                        "agents": [r.get("intent") for r in agent_results],
                        "answer_preview": answer[:120],          # 用于人工审阅
                        "tool_successes": tool_successes,        # 成功工具 → 正向信号
                        "tool_failures": tool_failures,          # 失败工具 → 负向信号
                        "agent_success": all(                    # 整体成功标志
                            r.get("result", {}).get("success", True) for r in agent_results
                        ),
                    },
                    ensure_ascii=False,
                ),
            }
            if session_id:
                action_args["session_id"] = session_id
            await execute_tool("memory.save_action", action_args)

            # D: 工具失败时向决策引擎写负反馈（降低相关推荐权重）
            if tool_failures:
                logger.info(f"工具失败反馈: {tool_failures}, intent={intent}")
                # decision_engine 通过 session cooldown 间接抑制相关推荐
                # 此处可扩展为直接调用 decide() 传入 failure_signal
        except Exception:
            logger.debug("memory save failed", exc_info=True)

    # D: greeting/complaint/followup_order 不覆盖 last_intent，保持追问链连续
    _transient_intents = {"greeting", "complaint", "security_denial", "negative_feedback", "clarify"}
    next_last_intent = state.get("last_intent", intent) if intent in _transient_intents else intent

    return {
        "response": answer,
        "last_intent": next_last_intent,
        "messages": [AIMessage(content=answer)],
    }
