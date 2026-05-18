"""商品/订单域工具 — 对齐《商品 API.md》七接口

所有工具只做参数校验 + HTTP 调用 + 透传 JSON。
切换 MENU_API_URL 即可指向真实上游（mock 与真实接口路径一致）。

site_id 不暴露给 LLM：唯一可信源是部署 env (UPSTREAM_AUTH_USERNAME)，
工具层在调用上游前自动注入；这样 LLM 看不到也无法填错（避免 token 与 site_id 不匹配）。
"""

import httpx

from core.config import MENU_API_URL, UPSTREAM_AUTH_USERNAME
from apps.moii.tools.upstream_auth import auth_request
from engine.tool_registry import register_tool, BusinessError, UpstreamError, invalidate_tool_cache


def _site_id() -> str:
    sid = (UPSTREAM_AUTH_USERNAME or "").strip()
    if not sid:
        raise BusinessError(
            "部署未配置 UPSTREAM_AUTH_USERNAME (= site_id)，无法调用上游商品/订单接口",
            tool_name="food",
        )
    return sid


def _require(args: dict, *keys: str) -> None:
    missing = [k for k in keys if args.get(k) in (None, "")]
    if missing:
        raise BusinessError(f"缺少必填参数: {missing}", tool_name="food")


async def _get(client: httpx.AsyncClient, path: str, params: dict) -> dict:
    return await auth_request(client, "GET", MENU_API_URL, path, params=params)


async def _post(client: httpx.AsyncClient, path: str, body: dict) -> dict:
    return await auth_request(client, "POST", MENU_API_URL, path, json=body)


def _fen_to_yuan(v) -> str:
    """sale_price 单位为分，转成 "X.XX元" 字符串给 LLM 明确识别"""
    try:
        return f"{int(v) / 100:.2f}元"
    except (TypeError, ValueError):
        return ""


def _format_prices(obj):
    """递归把所有 sale_price 字段从分转成 '元' 字符串。避免 LLM 看到 500 脑补成 30 元。"""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "sale_price" and isinstance(v, (int, float)):
                out[k] = _fen_to_yuan(v)
            else:
                out[k] = _format_prices(v)
        return out
    if isinstance(obj, list):
        return [_format_prices(x) for x in obj]
    return obj


# ── 1. 获取分类 ────────────────────────────────────────
#
# 上游 /api/goods/categories 把"真实商品分类"和"内置促销规则"放在同一个列表返回
# （按 API_OVERVIEW v 最新文档 type/type_value 枚举）：
#   type=1: 创建分类（店家自建，如 饮料/零食/快餐）
#   type=2: 内置分类（系统内置）
#     type_value=-1 推荐         ← 可下单视图，保留
#     type_value=1  限时促销    \
#     type_value=2  买N件打折    } 纯促销规则，丢弃（不是用户能"选浏览"的分类）
#     type_value=3  第N件打折    }
#     type_value=4  满额立减    /
#     type_value=5  商品套餐    ← 可下单实体，保留
#     type_value=6  其他        ← 噪声，丢弃
#
# 不过滤会让 LLM 把"买N件打折"当商品分类问用户"你想看哪个"，体验错乱。
_BUILTIN_NON_ORDERABLE_TYPE_VALUES = {1, 2, 3, 4, 6}


def _is_orderable_category(cat: dict) -> bool:
    """是否可作为"用户可浏览选购的分类"展示给 LLM。"""
    t = cat.get("type")
    if t == 2:
        return cat.get("type_value") not in _BUILTIN_NON_ORDERABLE_TYPE_VALUES
    return True


@register_tool(
    "food.categories",
    description="获取商品分类列表（已过滤纯促销规则，只返回可下单分类）",
)
async def goods_categories(args: dict, client) -> dict:
    result = await _get(client, "/api/goods/categories", {"site_id": _site_id()})
    if isinstance(result, dict) and isinstance(result.get("data"), list):
        result["data"] = [c for c in result["data"] if _is_orderable_category(c)]
    return result


# ── 2. 获取库存 ────────────────────────────────────────
@register_tool(
    "food.stock",
    description="查询商品库存（按仓库明细）",
    required_args=["goods_id"],
    optional_args=["type_id", "warehouse_id"],
)
async def goods_stock(args: dict, client) -> dict:
    _require(args, "goods_id")
    params = {"site_id": _site_id(), "goods_id": args["goods_id"]}
    if args.get("type_id") is not None:
        params["type_id"] = args["type_id"]
    if args.get("warehouse_id") is not None:
        params["warehouse_id"] = args["warehouse_id"]
    return await _get(client, "/api/goods/stock", params)


# ── 3. 获取商品列表 ────────────────────────────────────
@register_tool(
    "food.list",
    description="获取商品列表（必须传 category_id，不知道分类 ID 请先调 food.categories）",
    required_args=["category_id"],
    optional_args=["area_id", "level_id"],
)
async def goods_list(args: dict, client) -> dict:
    _require(args, "category_id")
    params = {"site_id": _site_id(), "category_id": args["category_id"]}
    for k in ("area_id", "level_id"):
        if args.get(k) is not None:
            params[k] = args[k]
    result = await _get(client, "/api/goods/list", params)
    # sale_price 分 → 元字符串，避免 LLM 瞎猜单位
    if isinstance(result, dict):
        result["data"] = _format_prices(result.get("data"))
    return result


# ── 3.5. 按商品名搜全店（命中 categories+list 的 tool_cache，无新上游请求） ──
@register_tool(
    "food.find_by_name",
    description=(
        "按商品名/关键词搜全店所有分类，返回匹配商品的 goods_id/category_id/sale_price/规格。"
        "用户问 \"X 多少钱\" / \"我要 X\" / \"有没有 X\" 时直接调这个，"
        "比挨个 food.list 遍历分类高效，**且不会因为猜错 category_id 漏掉商品**。"
    ),
    required_args=["name"],
)
async def goods_find_by_name(args: dict, client) -> dict:
    from engine.tool_registry import execute_tool

    name = (args.get("name") or "").strip()
    if not name or len(name) < 2:
        raise BusinessError(
            "name 不能为空且至少 2 字（避免单字误匹配）", tool_name="food.find_by_name"
        )

    cat_result = await execute_tool("food.categories", {})
    if not cat_result.get("success"):
        return {"data": [], "error": "无法获取分类列表"}
    cats = (cat_result.get("data") or {}).get("data") or []

    seen_ids: set = set()
    matches: list = []
    for cat in cats:
        cid = cat.get("id")
        if not cid:
            continue
        list_result = await execute_tool("food.list", {"category_id": cid})
        if not list_result.get("success"):
            continue
        items = (list_result.get("data") or {}).get("data") or []
        for it in items:
            gid = it.get("id")
            gn = (it.get("goods_name") or "").strip()
            if not gn or gid in seen_ids:
                continue
            # 双向子串匹配（用户说"可乐"找到"可口可乐"，说"可口可乐汽水 888ml"也能找到"可口可乐"）
            if name in gn or gn in name:
                seen_ids.add(gid)
                matches.append({
                    "goods_id": gid,
                    "goods_name": gn,
                    "category_id": cid,
                    "category_name": cat.get("name"),
                    "sale_price": it.get("sale_price"),
                    "price_info": it.get("price_info") or [],
                    "activity_info": it.get("activity_info") or {},
                })
    return {"data": matches}


# ── 4. 计算价格 ────────────────────────────────────────
@register_tool(
    "food.calc_price",
    description="下单前试算（商品/套餐/小料/活动折扣）",
    optional_args=[
        "goods", "packages", "client_id", "area_id", "user_card_md5",
        "shift_id", "user_level", "level_id", "from_type", "order_type",
        "sale_address", "paper_id", "user_name", "operator_name",
    ],
)
async def goods_calc_price(args: dict, client) -> dict:
    body = dict(args)
    body["site_id"] = _site_id()
    return await _post(client, "/api/order/calc-price", body)


# ── 5. 订单列表 ────────────────────────────────────────
@register_tool(
    "food.order_list",
    description="查询订单列表",
    optional_args=["limit"],
)
async def order_list(args: dict, client) -> dict:
    params = {"site_id": _site_id()}
    if args.get("limit") is not None:
        params["limit"] = args["limit"]
    return await _get(client, "/api/order/list", params)


# ── 6. 订单详情 ────────────────────────────────────────
@register_tool(
    "food.order_detail",
    description="查询订单详情",
    required_args=["order_code"],
)
async def order_detail(args: dict, client) -> dict:
    _require(args, "order_code")
    return await _get(
        client,
        "/api/order/detail",
        {"site_id": _site_id(), "order_code": args["order_code"]},
    )


# ── 7. 创建订单 ────────────────────────────────────────
@register_tool(
    "food.create_order",
    description="创建订单（入参与 calc_price 结构一致）",
    optional_args=[
        "goods", "packages", "client_id", "area_id", "user_card_md5",
        "shift_id", "user_level", "level_id", "from_type", "order_type",
        "sale_address", "paper_id", "user_name", "operator_name",
    ],
    retries=0,  # 副作用 POST：下单不幂等，5xx 后不能盲目重放
)
async def create_order(args: dict, client) -> dict:
    body = dict(args)
    body["site_id"] = _site_id()
    result = await _post(client, "/api/order/create", body)
    # 下单成功后清掉订单查询类缓存（TTL 10s，旧缓存会让用户刚下完单查列表/详情看到过期数据）
    invalidate_tool_cache("food.order_list", "food.order_detail")
    return result
