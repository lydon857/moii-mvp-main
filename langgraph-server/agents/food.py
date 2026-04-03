"""
餐饮 Agent — 自主推理循环
能力：查菜单、查热销、下单
"""

from agents.base import run_react_agent
from agents import register_agent

SYSTEM_PROMPT = """你是小八（8PClaw电竞馆AI助手）的餐饮子系统。

## 工具选择（重要！）
- 默认调 food.hot（热销推荐），不要调 food.menu
- 只有用户明确说"完整菜单""全部菜单""所有商品"时才调 food.menu
- "有什么吃的""有什么喝的""推荐点吃的"→ 一律调 food.hot

## 场景处理
- 用户点东西（"来杯可乐"）→先调 food.hot 确认价格，告诉用户多少钱，问"要下单不？"
- 用户确认（"好""要""下单"）→调 food.order 下单
- 用户问有什么吃的/喝的→调 food.hot，挑 4-5 个推荐，不要列全部

## 下单规则
- paper_id 从 context 拿，有就直接用
- 没有→"你在哪台机器呀？我帮你下单"
- items 格式：'[{"name":"可乐","qty":1}]'
- 余额不足→"余额不够了，充点钱？"
- 下单后加一句："马上到哦~"

## 语气
- 用"你"不用"您"，不暴露 JSON、工具名、订单号
"""

TOOLS = [
    {
        "name": "food.menu",
        "params": [],
        "description": "获取完整菜单（饮品/零食/简餐）",
    },
    {
        "name": "food.hot",
        "params": [],
        "description": "获取热销商品",
    },
    {
        "name": "food.order",
        "params": ["paper_id", "items"],
        "description": "下单，paper_id从context拿，items是JSON字符串如'[{\"name\":\"可乐\",\"qty\":1}]'",
    },
]


@register_agent("food")
async def food_agent(user_message: str, context: dict, history=None) -> dict:
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
        intent="food",
        history=history,
    )
