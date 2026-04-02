"""餐饮域工具 — 菜单、热销、下单"""

from config import MENU_API_URL
from tools.registry import register_tool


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
    required_args=["card_id", "items"],
)
async def food_order(args: dict, client) -> dict:
    resp = await client.post(
        f"{MENU_API_URL}/api/order",
        json={"card_id": args["card_id"], "items": args["items"]},
    )
    resp.raise_for_status()
    return resp.json()
