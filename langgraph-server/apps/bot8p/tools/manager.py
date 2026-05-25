"""店长端 Manager API 工具 — 对应上游 #8~#13。

Phase 3.1：直接走真实上游，mock 分支已清理。

site_id 不暴露给 LLM：唯一可信源是部署 env (UPSTREAM_AUTH_USERNAME)，
工具层自动注入，LLM 无法填错。
"""

from __future__ import annotations

from typing import Any

import httpx

from core.config import MENU_API_URL
from apps.bot8p.tools.auth import auth_request
from apps.bot8p.tools.utils import site_id as _site_id, fen_to_yuan as _fen_to_yuan
from engine.tool_registry import register_tool


async def _get(client: httpx.AsyncClient, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    return await auth_request(client, "GET", MENU_API_URL, path, params=params or {})


# 上游 schema 里"单位分"但不带 _amount/_fen 后缀的特殊字段
_EXTRA_FEN_KEYS = frozenset({"net_revenue"})


def _enrich_fen_fields(payload: object) -> object:
    """递归给分单位金额字段补一份 `*_yuan` 元字符串（原值保留）。

    规则（参见《店长端 API.md》）：
    - `*_amount`：上游店长端通用后缀（current_shift_revenue_amount /
      recharge_amount / sales_amount 等），单位分 → 增加同名 + `_yuan`。
    - `*_fen`：兼容历史/测试 stub（total_revenue_fen 之类），单位分 →
      增加去掉 `_fen` 后再加 `_yuan` 的 key（total_revenue_yuan）。
    - 白名单（`net_revenue` 等）：单位分但无后缀 → 增加 `_yuan`。
    """
    if isinstance(payload, dict):
        out = {}
        for k, v in payload.items():
            out[k] = _enrich_fen_fields(v)
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                continue
            if k.endswith("_amount"):
                out[f"{k}_yuan"] = _fen_to_yuan(v)
            elif k.endswith("_fen"):
                out[f"{k[:-4]}_yuan"] = _fen_to_yuan(v)
            elif k in _EXTRA_FEN_KEYS:
                out[f"{k}_yuan"] = _fen_to_yuan(v)
        return out
    if isinstance(payload, list):
        return [_enrich_fen_fields(x) for x in payload]
    return payload


# ── #8 健康探针 ────────────────────────────────────────────

@register_tool(
    "manager.health",
    description="检查店长端上游 API 是否可达（诊断工具，正常对话中不用）",
    system_only=True,  # P2-1：诊断探针，禁止 LLM intent 路径直调
)
async def manager_health(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    return await _get(client, "/api/manager/health", {"site_id": _site_id()})


# ── #9 当班概况 ────────────────────────────────────────────

@register_tool(
    "manager.shift",
    description="查询当前班次汇总数据：营收、上机时长、餐饮收入、高峰时段、新增会员数",
    intent_categories=["shift_report", "insight_query"],
)
async def shift_summary(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    result = await _get(
        client,
        "/api/manager/current-shift-summary",
        {"site_id": _site_id()},
    )
    if isinstance(result, dict):
        result["data"] = _enrich_fen_fields(result.get("data"))
    return result


# ── #10 门店上座率 ─────────────────────────────────────────

@register_tool(
    "manager.overview",
    description="查询门店当前上座率、空位数量、在线机器数",
    intent_categories=["revenue_query", "insight_query"],
)
async def store_overview(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    result = await _get(
        client,
        "/api/manager/store-overview",
        {"site_id": _site_id()},
    )
    if isinstance(result, dict):
        result["data"] = _enrich_fen_fields(result.get("data"))
    return result


# ── #11 营收统计 ────────────────────────────────────────────

@register_tool(
    "manager.revenue",
    description=(
        "查询营收统计。range_type 可选 today/week/month/custom（默认 today）；"
        "range_type=custom 时需传 start_datetime 和 end_datetime（YYYY-MM-DD HH:MM:SS），"
        "用于分时段对比（早/午/晚/夜各段、跨日区间等 insight 推理）"
    ),
    optional_args=["range_type", "start_datetime", "end_datetime"],
    intent_categories=["revenue_query", "insight_query"],
)
async def revenue_stats(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    range_type = args.get("range_type", "today")
    if range_type not in ("today", "week", "month", "custom"):
        range_type = "today"

    params: dict[str, Any] = {"site_id": _site_id(), "range_type": range_type}
    if range_type == "custom":
        start = args.get("start_datetime")
        end = args.get("end_datetime")
        if start and end:
            params["start_datetime"] = start
            params["end_datetime"] = end
        else:
            params["range_type"] = "today"

    result = await _get(client, "/api/manager/revenue-stats", params)
    if isinstance(result, dict):
        result["data"] = _enrich_fen_fields(result.get("data"))
    return result


# ── #12 会员等级分布 ────────────────────────────────────────

@register_tool(
    "manager.member_levels",
    description=(
        "查询会员等级分布统计：各等级人数和占比。"
        "range_type 可选 today/week/month/custom（默认 month）；"
        "range_type=custom 时需传 start_datetime 和 end_datetime（YYYY-MM-DD HH:MM:SS）"
    ),
    optional_args=["range_type", "start_datetime", "end_datetime"],
    intent_categories=["member_query", "insight_query"],
)
async def member_levels(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    range_type = args.get("range_type", "month")
    if range_type not in ("today", "week", "month", "custom"):
        range_type = "month"
    params: dict[str, Any] = {"site_id": _site_id(), "range_type": range_type}
    if range_type == "custom":
        start = args.get("start_datetime")
        end = args.get("end_datetime")
        if start and end:
            params["start_datetime"] = start
            params["end_datetime"] = end
        else:
            params["range_type"] = "month"
    result = await _get(
        client,
        "/api/manager/member-level-stats",
        params,
    )
    if isinstance(result, dict):
        result["data"] = _enrich_fen_fields(result.get("data"))
    return result


# ── #13 充值排行 ────────────────────────────────────────────

@register_tool(
    "manager.recharge_rank",
    description=(
        "查询会员充值金额排行榜。limit 返回条数（默认10，最大100）；"
        "range_type 统计周期 today/week/month/custom（默认 month）；"
        "range_type=custom 时需传 start_datetime 和 end_datetime（YYYY-MM-DD HH:MM:SS）"
    ),
    optional_args=["limit", "range_type", "start_datetime", "end_datetime"],
    intent_categories=["member_query", "insight_query"],
)
async def recharge_ranking(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    limit = int(args.get("limit") or 10)
    range_type = args.get("range_type", "month")
    if range_type not in ("today", "week", "month", "custom"):
        range_type = "month"

    params: dict[str, Any] = {"site_id": _site_id(), "limit": limit, "range_type": range_type}
    if range_type == "custom":
        start = args.get("start_datetime")
        end = args.get("end_datetime")
        if start and end:
            params["start_datetime"] = start
            params["end_datetime"] = end
        else:
            params["range_type"] = "month"
    result = await _get(client, "/api/manager/member-recharge-ranking", params)
    if isinstance(result, dict):
        result["data"] = _enrich_fen_fields(result.get("data"))
    return result
