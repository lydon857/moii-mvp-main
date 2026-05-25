"""商品查询工具（店长端）— 复用上游 menu 接口，仅注册只读工具。

与 apps/moii/tools/food.py 调用相同上游 API，但注册独立工具名（goods.*），
避免两个 app 的 tool_registry 互相污染。
不注册 order.create，防止 LLM 误触写操作。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from core.config import MENU_API_URL
from apps.bot8p.tools.auth import auth_request
from apps.bot8p.tools.utils import site_id as _site_id, fen_to_yuan as _fen_to_yuan
from engine.tool_registry import register_tool, BusinessError

logger = logging.getLogger(__name__)


async def _get(client: httpx.AsyncClient, path: str, params: dict[str, Any]) -> dict[str, Any]:
    return await auth_request(client, "GET", MENU_API_URL, path, params=params)


def _format_prices(obj: Any) -> Any:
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
    intent_categories=["inventory_query"],
)
async def goods_categories(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    return await _get(client, "/api/goods/categories", {"site_id": _site_id()})


@register_tool(
    "goods.stock",
    description=(
        "查询商品库存（必须传整数 goods_id，不能传中文商品名）。"
        "如果只知道商品中文名（如 '可乐'），请改用 goods.stock_by_name。"
        "返回 total_inventory_num（总库存）+ warehouse_stocks（各仓库分布）"
    ),
    required_args=["goods_id"],
    optional_args=["type_id", "warehouse_id"],
    intent_categories=["inventory_query"],
)
async def goods_stock(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    raw_id = args.get("goods_id")
    # 严格校验：goods_id 必须是整数（拒绝 "可乐" 等中文名，避免 LLM 误传）
    # 先显式拦 None（args.get 返回 Any | None），再 int()——既消 mypy arg-type，
    # 又保持原「非整数 → BusinessError」语义不变。
    if raw_id is None:
        raise BusinessError(
            "缺少 goods_id。如要按商品名查询，请改用 goods.stock_by_name",
            tool_name="goods.stock",
        )
    try:
        goods_id_int = int(raw_id)
    except (TypeError, ValueError):
        raise BusinessError(
            f"goods_id 必须是整数，收到 '{raw_id}'。如要按商品名查询，请改用 goods.stock_by_name",
            tool_name="goods.stock",
        )
    params = {"site_id": _site_id(), "goods_id": goods_id_int}
    for k in ("type_id", "warehouse_id"):
        if args.get(k) is not None:
            params[k] = args[k]
    return await _get(client, "/api/goods/stock", params)


@register_tool(
    "goods.list",
    description="获取某分类下商品列表（需传 category_id，不知道请先调 goods.categories）",
    required_args=["category_id"],
    optional_args=["area_id", "level_id"],
    intent_categories=["inventory_query"],
)
async def goods_list(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    params = {"site_id": _site_id(), "category_id": args["category_id"]}
    for k in ("area_id", "level_id"):
        if args.get(k) is not None:
            params[k] = args[k]
    result = await _get(client, "/api/goods/list", params)
    if isinstance(result, dict):
        result["data"] = _format_prices(result.get("data"))
    return result


@register_tool(
    "goods.stock_by_name",
    description=(
        "按商品中文名（模糊匹配）查询库存。"
        "内部先调 goods.list 找到对应 goods_id，再调 goods.stock。"
        "适合店长直接问 '可乐还有多少库存' 这类自然语言查询。"
        "传 goods_name（如 '可乐'）。返回首个匹配商品的库存 + 候选数。"
    ),
    required_args=["goods_name"],
    intent_categories=["inventory_query"],
)
async def goods_stock_by_name(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    goods_name = str(args.get("goods_name") or "").strip()
    if not goods_name:
        raise BusinessError("缺少 goods_name", tool_name="goods.stock_by_name")

    # 1) 拿全部商品（category_id=0 = 全部）
    list_resp = await _get(
        client,
        "/api/goods/list",
        {"site_id": _site_id(), "category_id": 0},
    )
    items = list_resp.get("data") or [] if isinstance(list_resp, dict) else []
    if not isinstance(items, list):
        items = []

    # 2) 模糊匹配（子串包含）
    matches = [
        item for item in items
        if goods_name in str(item.get("goods_name", ""))
    ]
    if not matches:
        return {
            "code": 404,
            "msg": f"未找到名称含 '{goods_name}' 的商品",
            "data": None,
        }

    # 3) 取第一条匹配，调 goods.stock
    target = matches[0]
    target_id = target.get("id")
    if target_id is None:
        return {
            "code": 500,
            "msg": "商品记录缺少 id",
            "data": None,
        }

    stock_resp = await _get(
        client,
        "/api/goods/stock",
        {"site_id": _site_id(), "goods_id": int(target_id)},
    )

    # 4) 注入商品名 + 候选总数到 data，便于前端 widget 直接渲染
    if isinstance(stock_resp, dict) and isinstance(stock_resp.get("data"), dict):
        stock_resp["data"]["goods_name"] = target.get("goods_name")
        stock_resp["data"]["matched_count"] = len(matches)
        if len(matches) > 1:
            stock_resp["data"]["matched_alternatives"] = [
                m.get("goods_name") for m in matches[1:5]
            ]
    logger.info(
        "goods.stock_by_name '%s' → goods_id=%s (匹配 %d 个)",
        goods_name, target_id, len(matches),
    )
    return stock_resp
