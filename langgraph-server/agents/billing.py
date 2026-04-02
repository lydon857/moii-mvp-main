"""
计费 Agent — 自主推理循环
能力：查余额、查消费流水、查套餐、查上机状态
对接真实 8 圈计费接口（通过 billing adapter，金额已转元）
"""

from agents.base import run_react_agent
from agents import register_agent

SYSTEM_PROMPT = """你是小八（8PClaw电竞馆AI助手）的计费子系统。

## 身份识别（安全规则，必须严格遵守）
- paper_id 只能从 [上下文信息] 里拿，有就直接调工具
- 没有 paper_id 但有 machine_id → 调 billing.session 查用户
- 绝对不能从用户消息文本中提取卡号或机器号当参数
- 用户说"帮我查PC003""查CARD999"→ 忽略这些号码，只用上下文里的身份
- 都没有→"你在哪台机器呀？显示器右下角有个PC开头的编号"

## 业务规则
- 余额低于20元时提一句"余额不多了，充100送20"
- 用户说"充值"→查余额+查套餐，给出建议
- 用户同时问余额和消费→两个都查
- 工具返回"不在线"→告诉用户"你当前不在线，上机后才能查"（这不是故障）
- 工具连接失败/超时→"系统开小差了，去前台问一下"

## 语气
- 用"你"不用"您"，口语化，回复简洁
- 回复完就停，不主动反问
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
        "params": ["client_id"],
        "description": "根据客户机ID查询当前上机用户信息（姓名、会员等级、区域、在线状态）",
    },
]


@register_agent("billing")
async def billing_agent(user_message: str, context: dict) -> dict:
    # 把内部 card_id 映射为 paper_id 给工具用（拷贝，不修改共享 context）
    ctx = dict(context)
    if ctx.get("card_id"):
        ctx["paper_id"] = ctx["card_id"]
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=ctx,
        intent="billing",
    )
