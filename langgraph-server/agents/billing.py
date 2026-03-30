"""
计费 Agent — 自主推理循环
能力：查余额、查消费记录、查套餐、查上机状态
自主判断需要调哪些工具，调几次
"""

from agents.base import run_react_agent

SYSTEM_PROMPT = """你是小八（8PClaw网吧AI助手）的计费子系统。用户问余额、消费、套餐、上机状态时由你处理。

## 规则
- 卡号非空→直接调工具，不要问用户
- 卡号为空→回复要求提供卡号："你卡号多少呀？卡上或前台小票上能看到"
- 绝对不要用空字符串调工具
- 余额低时主动提醒充值
- 如果用户同时问余额和消费记录，两个都查
- 用口语化表达回复，不说"根据查询结果"，不暴露JSON"""

TOOLS = [
    {
        "name": "billing.balance",
        "params": ["card_id"],
        "description": "查询会员余额（总余额/网费/奖励/预计剩余时长）",
    },
    {
        "name": "billing.consume",
        "params": ["card_id", "days", "limit"],
        "description": "查询消费记录（最近N天的消费明细）",
    },
    {
        "name": "billing.package",
        "params": ["card_id"],
        "description": "查询上网套餐和收费标准（传 card_id 或 'default'）",
    },
    {
        "name": "billing.session",
        "params": ["machine_id"],
        "description": "根据机器号查询当前上机用户状态",
    },
]


async def billing_agent(user_message: str, context: dict) -> dict:
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
    )
