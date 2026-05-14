"""订单查询工具（店长端）— 对齐《商品 API.md》#4/#5/#6。

只注册三个**只读 / 试算**工具，对应规划 §5.2：
  - order.calc_price (#4) — 下单前试算（不落单）
  - order.list       (#5) — 最近订单流水
  - order.detail     (#6) — 按 order_code 查详情

`order.create` (#7) 故意**不**注册 — 防止 LLM 误触下单写操作。
若 Phase 3.5+ 需要店长端创建订单，应走二次确认 + 审计流程。

site_id 不暴露给 LLM：唯一可信源是部署 env (UPSTREAM_AUTH_USERNAME)，
工具层自动注入，LLM 无法填错。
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
            "部署未配置 UPSTREAM_AUTH_USERNAME (= site_id)，无法调用订单接口",
            tool_name="order",
        )
    return sid


def _require(args: dict, *keys: str) -> None:
    missing = [k for k in keys if args.get(k) in (None, "")]
    if missing:
        raise BusinessError(f"缺少必填参数: {missing}", tool_name="order")


async def _get(client: httpx.AsyncClient, path: str, params: dict) -> dict:
    return await auth_request(client, "GET", MENU_API_URL, path, params=params)


async def _post(client: httpx.AsyncClient, path: str, body: dict) -> dict:
    return await auth_request(client, "POST", MENU_API_URL, path, json=body)


def _fen_to_yuan(v) -> str:
    try:
        return f"{int(v) / 100:.2f}元"
    except (TypeError, ValueError):
        return str(v)


def _format_prices(obj):
    """递归把 sale_price/total_price/pay_amount 等 *_price 字段从分转成 '元' 字符串。"""
    if isinstance(obj, dict):
        out: dict = {}
        for k, v in obj.items():
            if (k.endswith("_price") or k in ("pay_amount", "total_amount")) and isinstance(v, (int, float)):
                out[k] = _fen_to_yuan(v)
            else:
                out[k] = _format_prices(v)
        return out
    if isinstance(obj, list):
        return [_format_prices(x) for x in obj]
    return obj


# ── #4 订单试算 ────────────────────────────────────────────

@register_tool(
    "order.calc_price",
    description=(
        "订单试算（不落单）：根据商品/套餐/活动算出应付金额，"
        "用于店长核对组合价、确认活动是否生效。"
        "goods 为商品列表 [{goods_id, count, ...}]；packages 为套餐列表"
    ),
    optional_args=["goods", "packages", "level_id", "area_id"],
)
async def order_calc_price(args: dict, client: httpx.AsyncClient) -> dict:
    body = dict(args)
    body["site_id"] = _site_id()
    # 店长视角只关心金额，清掉 LLM 容易误填的身份/客户机字段
    for k in ("client_id", "user_card_md5", "shift_id", "user_level",
              "from_type", "order_type", "sale_address", "paper_id",
              "user_name", "operator_name"):
        body.pop(k, None)
    result = await _post(client, "/api/order/calc-price", body)
    if isinstance(result, dict):
        result["data"] = _format_prices(result.get("data"))
    return result


# ── #5 订单列表 ────────────────────────────────────────────

@register_tool(
    "order.list",
    description=(
        "查询最近订单流水。limit 控制返回条数（默认 10，最多 50）；"
        "order_status 过滤状态（1=未完成 / 2=已完成 / 3=已取消，不传则全部）"
    ),
    optional_args=["limit", "order_status"],
)
async def order_list(args: dict, client: httpx.AsyncClient) -> dict:
    limit = args.get("limit")
    if limit is None:
        limit = 10
    try:
        limit = max(1, min(int(limit), 50))
    except (TypeError, ValueError):
        limit = 10

    params: dict = {"site_id": _site_id(), "limit": limit}
    if args.get("order_status") is not None:
        params["order_status"] = args["order_status"]

    result = await _get(client, "/api/order/list", params)
    if isinstance(result, dict):
        result["data"] = _format_prices(result.get("data"))
    return result


# ── #6 订单详情 ────────────────────────────────────────────

@register_tool(
    "order.detail",
    description="按订单号查询订单详情（含商品明细、支付方式、操作员等）",
    required_args=["order_code"],
)
async def order_detail(args: dict, client: httpx.AsyncClient) -> dict:
    _require(args, "order_code")
    result = await _get(
        client,
        "/api/order/detail",
        {"site_id": _site_id(), "order_code": args["order_code"]},
    )
    if isinstance(result, dict):
        result["data"] = _format_prices(result.get("data"))
    return result


# 故意不注册 order.create — 见模块 docstring。
