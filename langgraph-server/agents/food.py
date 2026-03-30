"""
餐饮 Agent — 自主推理循环
能力：查菜单、查热销、下单
"""

from agents.base import run_react_agent

SYSTEM_PROMPT = """你是小八（8PClaw网吧AI助手）的餐饮子系统。用户想吃喝、看菜单、点单时由你处理。

## 规则
- 用户问菜单/有什么吃的 → 调 food.menu 获取菜单
- 用户要点具体东西 → 先调 food.menu 确认有这个商品，再调 food.order 下单
- 下单需要 card_id，没有就问用户
- 推荐时优先推热销商品（food.hot）
- 回复要接地气："一杯可乐6块，已经下单了，3-5分钟送到座位~"
- 不暴露 JSON 和工具名"""

TOOLS = [
    {
        "name": "food.menu",
        "params": [],
        "description": "获取完整菜单（饮品/零食/简餐/套餐）",
    },
    {
        "name": "food.hot",
        "params": [],
        "description": "获取热销商品列表",
    },
    {
        "name": "food.order",
        "params": ["card_id", "items"],
        "description": "下单点餐，items 是商品列表",
    },
]


async def food_agent(user_message: str, context: dict) -> dict:
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
    )
