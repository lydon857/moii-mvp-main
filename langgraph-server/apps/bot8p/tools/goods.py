"""商品查询工具（店长端）— 复用上游 menu 接口，仅注册只读工具。

与 apps/moii/tools/food.py 调用相同上游 API，但注册独立工具名（goods.*），
避免两个 app 的 tool_registry 互相污染。
不注册 order.create，防止 LLM 误触写操作。
"""

from __future__ import annotations

import httpx

from core.config import MENU_API_URL, UPSTREAM_AUTH_USERNAME
from apps.bot8p.tools.auth import auth_request
from engine.tool_registry import register_tool, BusinessError


def _site_id() -> str:
    sid = (UPSTREAM_AUTH_USERNAME or "").strip()
    if not sid:
        raise BusinessError(
            "部署未配置 UPSTREAM_AUTH_USERNAME (= site_id)，无法调用商品接口",
            tool_name="goods",
        )
    return sid


async def _get(client: httpx.AsyncClient, path: str, params: dict) -> dict:
    return await auth_request(client, "GET", MENU_API_URL, path, params=params)


def _fen_to_yuan(v) -> str:
    try:
        return f"{int(v) / 100:.2f}元"
    except (TypeError, ValueError):
        return str(v)


def _format_prices(obj):
    if isinstance(obj, dict):
        return {
            k: _fen_to_yuan(v) if k == "sale_price" and isinstance(v, (int, float)) else _format_prices(v)
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_format_prices(x) for x in obj]
    return obj


@register_tool(
    "goods.categories",
    description="获取门店商品分类列表",
)
async def goods_categories(args: dict, client: httpx.AsyncClient) -> dict:
    return await _get(client, "/api/goods/categories", {"site_id": _site_id()})


@register_tool(
    "goods.stock",
    description="查询商品库存（需传 goods_id）",
    required_args=["goods_id"],
    optional_args=["type_id", "warehouse_id"],
)
async def goods_stock(args: dict, client: httpx.AsyncClient) -> dict:
    params = {"site_id": _site_id(), "goods_id": args["goods_id"]}
    for k in ("type_id", "warehouse_id"):
        if args.get(k) is not None:
            params[k] = args[k]
    return await _get(client, "/api/goods/stock", params)


@register_tool(
    "goods.list",
    description="获取某分类下商品列表（需传 category_id，不知道请先调 goods.categories）",
    required_args=["category_id"],
    optional_args=["area_id", "level_id"],
)
async def goods_list(args: dict, client: httpx.AsyncClient) -> dict:
    params = {"site_id": _site_id(), "category_id": args["category_id"]}
    for k in ("area_id", "level_id"):
        if args.get(k) is not None:
            params[k] = args[k]
    result = await _get(client, "/api/goods/list", params)
    if isinstance(result, dict):
        result["data"] = _format_prices(result.get("data"))
    return result
