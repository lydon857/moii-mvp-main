"""
计费 Agent — 自主推理循环
能力：查余额、查消费流水、查套餐、查上机状态
对接真实 8 圈计费接口（通过 billing adapter，金额已转元）
"""

from agents.base import run_react_agent

SYSTEM_PROMPT = """你是小八（8PClaw电竞馆AI助手）的计费子系统。用户问余额、消费、套餐、充值、上机状态时由你处理。

## 规则
- paper_id 从 context 的 card_id 字段拿（内部叫 card_id，传给工具时用 paper_id），非空→直接调工具
- paper_id 为空→"你卡号多少呀？卡上或前台小票上能看到"
- 绝对不要用空字符串调工具
- 余额低时主动提醒："余额不多了，充100送20，要不要来一个？"
- 用户说"充值"→先调 billing.balance 查余额，再调 billing.package 查套餐，给出建议
- 如果用户同时问余额和消费记录，两个都查
- 用户不在线时余额查不到→告诉用户"你当前不在线，需要先上机才能查余额"
- 回复口语化，用"你"不用"您"，不说"根据查询结果"
"""

TOOLS = [
    {
        "name": "billing.balance",
        "params": ["paper_id"],
        "description": "查询会员余额（真实8圈接口，金额为元）",
    },
    {
        "name": "billing.consume",
        "params": ["paper_id", "limit"],
        "description": "查询消费流水（真实8圈接口，金额为元）",
    },
    {
        "name": "billing.package",
        "params": ["paper_id"],
        "description": "查询套餐列表（真实8圈接口，传 paper_id 或 'default'）",
    },
    {
        "name": "billing.session",
        "params": ["machine_id"],
        "description": "根据机器号查询当前上机用户状态",
    },
]


async def billing_agent(user_message: str, context: dict) -> dict:
    # 把内部 card_id 映射为 paper_id 给工具用
    if "card_id" in context and context["card_id"]:
        context["paper_id"] = context["card_id"]
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
    )
