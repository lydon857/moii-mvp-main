"""餐饮域工具 — 菜单、热销、下单"""

import re

from config import MENU_API_URL
from tools.registry import register_tool, BusinessError


@register_tool(
    "food.menu",
    description="获取完整菜单（饮品/零食/简餐/套餐）",
    required_args=[],
)
async def menu_query(args: dict, client) -> dict:
    resp = await client.get(f"{MENU_API_URL}/api/products")
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "food.hot",
    description="获取热销商品列表",
    required_args=[],
)
async def hot_query(args: dict, client) -> dict:
    resp = await client.get(f"{MENU_API_URL}/api/products/hot")
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "food.order",
    description="下单点餐",
    required_args=["paper_id", "items"],
)
async def food_order(args: dict, client) -> dict:
    paper_id = args["paper_id"]
    if not re.fullmatch(r'[A-Za-z0-9\-_]{4,80}', paper_id):
        raise BusinessError("卡号格式不对", tool_name="food.order")
    items = args["items"]
    if not isinstance(items, list) or not items:
        raise BusinessError("请告诉我你要点什么", tool_name="food.order")
    resp = await client.post(
        f"{MENU_API_URL}/api/order",
        json={"paper_id": paper_id, "items": items},
    )
    resp.raise_for_status()
    return resp.json()
