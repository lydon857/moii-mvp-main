"""
aggregator 节点 — 汇总多个 Agent 的结果，生成最终回复
单 Agent 结果 → 直接使用其回复
多 Agent 结果 → LLM 融合成一段连贯的回复
同时负责：更新 last_intent、保存记忆
"""

from __future__ import annotations

import json

from langchain_core.messages import AIMessage, HumanMessage

from llm import get_llm
from state import AgentState
from tools import execute_tool


_MERGE_SYSTEM = """你是小八，8PClaw网吧的AI助手。现在你需要把多个回复合并成一段自然、连贯的回复。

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

    last_msg = ""
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            last_msg = msg.content
            break

    # ── 单 Agent → 直接使用 ──
    if len(agent_results) == 1:
        r = agent_results[0]
        result = r.get("result", {})
        answer = result.get("answer", "抱歉，我没理解你的意思")
        intent = r.get("intent", "faq")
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

    # ── 静默保存记忆 ──
    user_id = state.get("user_id", "")
    store_id = state.get("store_id", "")
    card_id = state.get("card_id", "")
    if user_id:
        try:
            await execute_tool("memory.save_action", {
                "user_id": user_id,
                "action_type": intent,
                "store_id": store_id,
                "text_content": last_msg,
                "content": json.dumps(
                    {"intent": intent, "card_id": card_id, "agents": [r.get("intent") for r in agent_results]},
                    ensure_ascii=False,
                ),
            })
        except Exception:
            pass

    return {
        "response": answer,
        "last_intent": intent,
        "messages": [AIMessage(content=answer)],
    }
