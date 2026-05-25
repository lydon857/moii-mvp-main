"""店内配置改写工具（店长端）— Phase 3.5 占位 stub。

**当前阶段不可用**：上游写 API 未就绪（W1-W5，见规划 §11.1）。

设计目标：
  - 写操作严禁直调上游，必须经过 skills/config_mod/ 的二次确认流程
  - 每次调用都必须落 bot8p_audit_log（含 confirm_token + before/after diff）
  - 工具层强制要求 confirm_token，未确认禁止执行（防 LLM 自动续写绕过）
  - 失败时尝试上游回滚（依赖上游 W 系列接口的 change_id）

注册策略：
  - 这些函数**已注册** `@register_tool`，但函数体抛 BusinessError 拦截
  - 让 LLM 能"看到"工具存在（用于回答"你能不能改价格" → "暂时不能"）
  - 但任何实际调用都立即被拒绝，不会真的发请求到上游

待 Phase 3.5 W1-W5 上游就绪后：
  - 把 _NOT_IMPLEMENTED 改成实际 _post 调用
  - 在 skills/config_mod/skill.md 里加 confirm_token 流程
  - 联调审计回滚链路
"""

from __future__ import annotations

from typing import Any

import httpx

from engine.tool_registry import register_tool, BusinessError


_NOT_IMPLEMENTED_MSG = (
    "改配置功能暂未开放：上游写接口尚未就绪（依赖 W1-W5 by 陈洪印）。"
    "目前八哥只能查不能改，等接口上线后会通知。"
)


def _block(tool_name: str) -> dict[str, Any]:
    """统一拦截入口 — 抛 BusinessError 让 graph 走兜底分支。"""
    raise BusinessError(_NOT_IMPLEMENTED_MSG, tool_name=tool_name)


# ── W1 修改商品价格 ──────────────────────────────────────────

@register_tool(
    "config.set_goods_price",
    description=(
        "[暂未启用] 修改商品售价。"
        "需 confirm_token（二次确认）。"
        "new_price 单位为分（500 = 5元）。"
        "Phase 3.5 上线"
    ),
    required_args=["goods_id", "new_price", "confirm_token"],
    optional_args=["price_id", "operator"],
    intent_categories=["config_modify"],
)
async def set_goods_price(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    return _block("config.set_goods_price")


# ── W2 修改商品上下架 ────────────────────────────────────────

@register_tool(
    "config.set_goods_status",
    description=(
        "[暂未启用] 修改商品上下架状态（status: 1=上架, 0=下架）。"
        "需 confirm_token。Phase 3.5 上线"
    ),
    required_args=["goods_id", "status", "confirm_token"],
    optional_args=["operator"],
    intent_categories=["config_modify"],
)
async def set_goods_status(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    return _block("config.set_goods_status")


# ── W3 修改会员等级阈值 ──────────────────────────────────────

@register_tool(
    "config.set_member_level_threshold",
    description=(
        "[暂未启用] 修改会员等级累计消费门槛。"
        "需 confirm_token。Phase 3.5 上线"
    ),
    required_args=["account_level", "threshold_amount", "confirm_token"],
    optional_args=["operator"],
    intent_categories=["config_modify"],
)
async def set_member_level_threshold(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    return _block("config.set_member_level_threshold")


# ── W4 修改时段计费 ──────────────────────────────────────────

@register_tool(
    "config.set_billing_period",
    description=(
        "[暂未启用] 修改时段计费策略（夜间/白班单价、起止时间）。"
        "需 confirm_token。Phase 3.5 上线"
    ),
    required_args=["period_id", "start_time", "end_time", "rate", "confirm_token"],
    optional_args=["operator"],
    intent_categories=["config_modify"],
)
async def set_billing_period(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    return _block("config.set_billing_period")


# ── W5 修改区域单价 ──────────────────────────────────────────

@register_tool(
    "config.set_area_rate",
    description=(
        "[暂未启用] 修改区域上机单价（VIP/普通区差异）。"
        "需 confirm_token。Phase 3.5 上线"
    ),
    required_args=["area_id", "rate", "confirm_token"],
    optional_args=["operator"],
    intent_categories=["config_modify"],
)
async def set_area_rate(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    return _block("config.set_area_rate")
