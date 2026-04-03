"""
dispatcher 节点 — 根据意图分派 Agent
单意图 → 分派 1 个 Agent
多意图 → 解析出多个意图，分派多个 Agent 并行执行
替代原来的 planner + executor
"""

from __future__ import annotations

import asyncio
import json

from langchain_core.messages import HumanMessage, AIMessage

from llm import get_llm
from state import AgentState, get_last_user_message
from agents import AGENT_REGISTRY, get_agent

_DECOMPOSE_SYSTEM = """你是意图分解器。把用户的多意图消息拆分成独立的子任务。

输出严格JSON数组，每个元素是一个子任务：
[{"intent": "意图类别", "sub_query": "这部分要做什么"}]

可用意图: billing, fault, food, game, faq

示例：
用户: "CARD001查余额，顺便推荐个通宵游戏"
→ [{"intent": "billing", "sub_query": "CARD001查余额"}, {"intent": "game", "sub_query": "推荐个通宵游戏"}]

用户: "PC003电脑卡了，再来杯可乐"
→ [{"intent": "fault", "sub_query": "PC003电脑卡了"}, {"intent": "food", "sub_query": "来杯可乐"}]"""


def _extract_history(messages: list, n: int = 6) -> list[tuple[str, str]]:
    """
    从 state.messages 提取最近 N 轮对话（不含当前轮），
    返回 [(role, content), ...] 供 run_react_agent 注入。
    """
    history = []
    for msg in messages:
        if isinstance(msg, HumanMessage):
            history.append(("user", msg.content))
        elif isinstance(msg, AIMessage):
            history.append(("assistant", msg.content))
    # 去掉最后一条（当前用户消息，dispatcher 会单独传），取最近 n 条
    if history and history[-1][0] == "user":
        history = history[:-1]
    return history[-n:]


async def dispatcher_node(state: AgentState) -> dict:
    intent = state.get("intent", "faq")
    last_msg = get_last_user_message(state)

    # 构建 Agent 上下文
    context = {
        "paper_id": state.get("paper_id", ""),
        "machine_id": state.get("machine_id", ""),
        "user_id": state.get("user_id", ""),
        "site_id": state.get("site_id", ""),
        "user_memory": state.get("user_memory", ""),
    }

    # A: 提取多轮历史，传给 agent
    history = _extract_history(state.get("messages", []))

    auth_level = state.get("auth_level", "anonymous")

    # ── 需要身份的意图：未识别时降级引导，不调 Agent ──
    # billing FAQ（充值优惠、怎么查消费、办卡）不需要身份，正常走 agent
    _BILLING_FAQ_KW = ["充100", "充值", "优惠", "怎么查", "怎么办", "办卡", "收费", "多少钱"]
    is_billing_faq = intent == "billing" and any(kw in last_msg for kw in _BILLING_FAQ_KW) and not any(
        kw in last_msg for kw in ["余额", "还剩", "卡里", "消费记录", "花了多少", "流水", "扣费", "账单", "剩多少"]
    )

    if intent == "billing" and auth_level != "identified" and not is_billing_faq:
        agent_results = [{"intent": intent, "result": {
            "answer": "查余额、消费记录这些需要先确认你的身份。你在哪台机器上？告诉我显示器右下角的编号（比如PC017），我帮你查~",
            "tool_calls": [], "success": True,
        }}]
        return {"agent_results": agent_results}

    if intent == "fault" and auth_level == "anonymous":
        agent_results = [{"intent": intent, "result": {
            "answer": "报障需要知道是哪台机器有问题，告诉我机器编号就行~",
            "tool_calls": [], "success": True,
        }}]
        return {"agent_results": agent_results}

    if intent == "security_denial":
        # ── 安全拦截：拒绝越权/危险操作 ──
        agent_results = [{"intent": "security_denial", "result": {
            "answer": "抱歉，我没有权限执行这个操作哦。如果有需要，你可以去前台找工作人员处理~",
            "tool_calls": [], "success": True,
        }}]
    elif intent == "negative_feedback":
        # ── 负反馈：直接回应，不调 Agent ──
        agent_results = [{"intent": "negative_feedback", "result": {
            "answer": "好的，不推了~有需要随时找我",
            "tool_calls": [], "success": True,
        }}]
    elif intent == "greeting":
        # C: 打招呼：零 LLM，直接回应
        import random
        greetings = [
            "哟，来了~有什么需要帮的尽管说",
            "在的~查余额、点餐、报障都可以找我",
            "嘿~我是小八，有啥事儿？",
        ]
        user_name = state.get("user_name", "")
        answer = f"{user_name}来了~有什么需要帮的？" if user_name else random.choice(greetings)
        agent_results = [{"intent": "greeting", "result": {
            "answer": answer, "tool_calls": [], "success": True,
        }}]
    elif intent == "complaint":
        # C: 投诉：安抚 + 记录，不调 Agent
        agent_results = [{"intent": "complaint", "result": {
            "answer": "听到你说这些，真的很抱歉给你带来不好的体验。我已经把你的反馈记下来了，会转给相关负责人处理。有什么具体的问题我也可以帮你想办法~",
            "tool_calls": [], "success": True,
        }}]
    elif intent == "followup_order":
        # C: 追单：复用 food agent，查询最近订单状态
        agent_fn = get_agent("food")
        result = await agent_fn("查询我最近的订单状态，用户刚才下了单，现在问到了没", context, history=history)
        agent_results = [{"intent": "followup_order", "result": result}]
    elif intent == "clarify":
        # ── 质量控制：问题模糊，根据上轮意图智能追问 ──
        last_intent = state.get("last_intent", "")
        clarify_map = {
            "billing": "你是想查余额、消费记录、还是套餐？",
            "fault": "电脑啥问题？卡了、没声音、还是别的？",
            "food": "想吃点啥？看看菜单还是直接点？",
            "game": "想玩什么类型的？射击、竞技还是休闲？",
        }
        clarify_msg = clarify_map.get(last_intent, "嘿，你是想查余额、推荐游戏、点吃的、还是电脑有问题？说具体点我好帮你~")
        agent_results = [{"intent": "clarify", "result": {
            "answer": clarify_msg,
            "tool_calls": [], "success": True,
        }}]
    elif intent == "multi":
        # ── 多意图：先分解，再并行分派 ──
        sub_tasks = await _decompose_intents(last_msg)
        agent_results = await _run_agents_parallel(sub_tasks, context, history=history)
    else:
        # ── 单意图：直接分派，传入多轮历史 ──
        agent_fn = get_agent(intent) or get_agent("faq")
        result = await agent_fn(last_msg, context, history=history)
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
                if t["intent"] in AGENT_REGISTRY:
                    valid.append(t)
        return valid if valid else [{"intent": "faq", "sub_query": message}]
    except (json.JSONDecodeError, ValueError):
        return [{"intent": "faq", "sub_query": message}]


async def _run_agents_parallel(
    sub_tasks: list[dict], context: dict, history=None
) -> list[dict]:
    """并行运行多个 Agent"""

    async def _run_one(task: dict) -> dict:
        intent = task["intent"]
        sub_query = task["sub_query"]
        agent_fn = get_agent(intent) or get_agent("faq")
        result = await agent_fn(sub_query, context, history=history)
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
