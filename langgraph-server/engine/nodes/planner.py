# DEPRECATED: v8.0 遗留代码，v8.1 不再使用。保留供参考，后续可删除。
"""
planner 节点 — 多步计划生成
仅在 router 判定 intent=multi 或 confidence 较低需要拆解时触发。
单一明确意图直接跳过 planner → executor。
"""

from __future__ import annotations

import json

from core.config import MAX_PLAN_STEPS
from core.llm import get_llm
from core.state import AgentState, get_last_user_message

# ── 可用工具清单（给 LLM 参考） ──────────────────────────

_TOOLS_DESC = """可用工具列表：
- billing.balance(paper_id): 查询余额（真实8圈接口，金额为元）
- billing.consume(paper_id, limit?): 查询消费流水（真实8圈接口）
- billing.package(paper_id): 查询套餐列表（真实8圈接口）
- billing.session(machine_id): 查询机器上机状态
- fault.status(machine_id): 查询机器运行状态
- fault.report(machine_id, reason): 报告故障
- fault.restart(machine_id): 远程重启机器
- food.categories(site_id): 商品分类
- food.list(site_id, category_id?): 商品列表
- food.stock(site_id, goods_id): 库存查询
- food.calc_price(site_id, goods, packages): 下单前试算
- food.create_order(site_id, goods, packages): 创建订单
- food.order_list(site_id, limit?): 订单列表
- food.order_detail(site_id, order_code): 订单详情
- rag.game(query): 搜索游戏推荐知识库
- rag.faq(query): 搜索电竞馆FAQ知识库
- memory.get(paper_id): 获取用户画像
- memory.save_action(paper_id, action_type, content?): 记录行为"""

_PLANNER_SYSTEM = f"""你是墨一(MOOI)网吧AI助手的计划生成器。根据用户请求，生成一个有序的工具调用计划。

{_TOOLS_DESC}

规则：
1. 每步一个工具调用，最多{MAX_PLAN_STEPS}步
2. 如果某步依赖前一步的结果，在 depends_on 中标注
3. 无依赖关系的步骤可以并行（相同 step 编号）
4. 尽量精简，不要多余步骤

输出严格JSON数组格式（不要输出其他内容）：
[{{"step": 1, "action": "描述", "tool": "工具名", "args": {{"参数": "值"}}}}]

上下文信息：
- paper_id: {{paper_id}}
- machine_id: {{machine_id}}

示例：
用户: "查余额再推荐个通宵游戏"
paper_id: "Y-D5C973214C71C17C2969D61D7A070914-UC"
→ [
  {{"step": 1, "action": "查询余额", "tool": "billing.balance", "args": {{"paper_id": "Y-D5C973214C71C17C2969D61D7A070914-UC"}}}},
  {{"step": 1, "action": "搜索通宵游戏推荐", "tool": "rag.game", "args": {{"query": "通宵玩什么游戏推荐"}}}},
]

用户: "看看PC003什么情况"
machine_id: "PC003"
→ [{{"step": 1, "action": "查询机器状态", "tool": "fault.status", "args": {{"machine_id": "PC003"}}}}]"""


async def planner_node(state: AgentState) -> dict:
    intent = state.get("intent", "")
    paper_id = state.get("paper_id", "")
    machine_id = state.get("machine_id", "")

    # ── 单一意图：直接生成固定计划，不用 LLM ──
    if intent != "multi":
        plan = _make_simple_plan(intent, paper_id, machine_id, state)
        return {"plan": plan}

    # ── 多意图：用 LLM 生成计划 ──
    last_msg = get_last_user_message(state)

    system_prompt = _PLANNER_SYSTEM.replace("{{paper_id}}", paper_id or "未知").replace(
        "{{machine_id}}", machine_id or "未知"
    )

    llm = await get_llm(temperature=0.1, json_mode=True)

    resp = await llm.ainvoke([
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": last_msg},
    ])

    try:
        plan = json.loads(resp.content)
        if not isinstance(plan, list):
            plan = [plan]
        # 截断过长计划
        plan = plan[:MAX_PLAN_STEPS]
    except (json.JSONDecodeError, ValueError):
        # LLM 输出不合法，回退到 FAQ
        plan = _make_simple_plan("faq", paper_id, machine_id, state)

    return {"plan": plan}


def _make_simple_plan(
    intent: str, paper_id: str, machine_id: str, state: AgentState
) -> list[dict]:
    """单一意图的固定计划模板，无需 LLM"""

    last_msg = get_last_user_message(state)

    if intent == "billing":
        if paper_id:
            return [{"step": 1, "action": "查询余额", "tool": "billing.balance", "args": {"paper_id": paper_id}}]
        return []  # 无卡号，responder 会要求提供

    elif intent == "fault":
        if machine_id:
            return [{"step": 1, "action": "查询机器状态", "tool": "fault.status", "args": {"machine_id": machine_id}}]
        return []

    elif intent == "food":
        site_id = state.get("site_id", "")
        return [{"step": 1, "action": "获取商品列表", "tool": "food.list", "args": {"site_id": site_id}}]

    elif intent == "game":
        return [{"step": 1, "action": "搜索游戏推荐", "tool": "rag.game", "args": {"query": last_msg}}]

    elif intent == "faq":
        return [{"step": 1, "action": "搜索FAQ", "tool": "rag.faq", "args": {"query": last_msg}}]

    return []
