"""
dispatcher 节点 — 根据意图分派 Agent
单意图 → 分派 1 个 Agent
多意图 → 解析出多个意图，分派多个 Agent 并行执行
替代原来的 planner + executor
"""

from __future__ import annotations

import asyncio
import json

from langchain_core.messages import HumanMessage

from llm import get_llm
from state import AgentState
from agents import billing_agent, fault_agent, food_agent, game_agent, faq_agent

# 意图 → Agent 映射
_AGENT_MAP = {
    "billing": billing_agent,
    "fault": fault_agent,
    "food": food_agent,
    "game": game_agent,
    "faq": faq_agent,
}

_DECOMPOSE_SYSTEM = """你是意图分解器。把用户的多意图消息拆分成独立的子任务。

输出严格JSON数组，每个元素是一个子任务：
[{"intent": "意图类别", "sub_query": "这部分要做什么"}]

可用意图: billing, fault, food, game, faq

示例：
用户: "CARD001查余额，顺便推荐个通宵游戏"
→ [{"intent": "billing", "sub_query": "CARD001查余额"}, {"intent": "game", "sub_query": "推荐个通宵游戏"}]

用户: "PC003电脑卡了，再来杯可乐"
→ [{"intent": "fault", "sub_query": "PC003电脑卡了"}, {"intent": "food", "sub_query": "来杯可乐"}]"""


async def dispatcher_node(state: AgentState) -> dict:
    intent = state.get("intent", "faq")
    last_msg = ""
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            last_msg = msg.content
            break

    # 构建 Agent 上下文
    context = {
        "card_id": state.get("card_id", ""),
        "machine_id": state.get("machine_id", ""),
        "user_id": state.get("user_id", ""),
        "store_id": state.get("store_id", ""),
        "user_memory": state.get("user_memory", ""),
    }

    if intent == "multi":
        # ── 多意图：先分解，再并行分派 ──
        sub_tasks = await _decompose_intents(last_msg)
        agent_results = await _run_agents_parallel(sub_tasks, context)
    else:
        # ── 单意图：直接分派 ──
        agent_fn = _AGENT_MAP.get(intent, faq_agent)
        result = await agent_fn(last_msg, context)
        agent_results = [{"intent": intent, "result": result}]

    return {"agent_results": agent_results}


async def _decompose_intents(message: str) -> list[dict]:
    """用 LLM 将多意图消息拆分成子任务"""
    llm = await get_llm(temperature=0.1, json_mode=True)

    resp = await llm.ainvoke([
        {"role": "system", "content": _DECOMPOSE_SYSTEM},
        {"role": "user", "content": message},
    ])

    try:
        tasks = json.loads(resp.content)
        if not isinstance(tasks, list):
            tasks = [tasks]
        # 校验格式
        valid = []
        for t in tasks:
            if isinstance(t, dict) and "intent" in t and "sub_query" in t:
                if t["intent"] in _AGENT_MAP:
                    valid.append(t)
        return valid if valid else [{"intent": "faq", "sub_query": message}]
    except (json.JSONDecodeError, ValueError):
        return [{"intent": "faq", "sub_query": message}]


async def _run_agents_parallel(
    sub_tasks: list[dict], context: dict
) -> list[dict]:
    """并行运行多个 Agent"""

    async def _run_one(task: dict) -> dict:
        intent = task["intent"]
        sub_query = task["sub_query"]
        agent_fn = _AGENT_MAP.get(intent, faq_agent)
        result = await agent_fn(sub_query, context)
        return {"intent": intent, "sub_query": sub_query, "result": result}

    results = await asyncio.gather(
        *[_run_one(t) for t in sub_tasks],
        return_exceptions=True,
    )

    agent_results = []
    for r in results:
        if isinstance(r, Exception):
            agent_results.append({
                "intent": "error",
                "result": {"answer": f"Agent 执行出错: {r}", "success": False},
            })
        else:
            agent_results.append(r)

    return agent_results
