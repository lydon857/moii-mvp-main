"""bot8p 工具输出契约 Pydantic schemas（responder schema 守卫用）。

⚠️ 2026-05-22 修正（PR156 P1，feiyu9090 review）：原 schemas 按 PRD §3.1.x 的
**理想契约**写（`amount`/`time_range`/`orders`/`steps` …），与工具**真实上游返回**
完全对不上 —— 真实链路里 manager/order 工具 handler 返回上游包裹
``{code, msg, data: <业务内层>}``，业务内层字段是 `sales_amount` / `net_revenue` /
`settlement_summary` / `rankings` 这类（见 `docs/店长端 API.md` §5/§9/§11/§12/§13）。
理想契约 schema 会把**正常**返回判为格式错误，responder 永远兜底成
"数据格式异常，请稍后再试。"。

修正原则：
1. schema 一律按**真实上游业务内层形态**写（envelope 由
   `responder.collect_tool_results` 统一剥一层后再喂进来）。
2. **宽松校验**——只 require 上游文档保证恒在、且能区分形态的稳定字段；可空字段
   (`object | null` 的子段) 用 Optional/默认值；嵌套数组用 `list[dict]` 不深挖，
   避免上游多/少一个子字段就 **误杀**正常返回（review 关注点正是"误杀"）。
3. 仅映射"schema 已确认匹配该工具真实返回形态"的工具；其余不映射 = 放行。

映射按 `tool_name`（`SCHEMA_BY_TOOL`）而非按 intent：tool_name 是输出形态的稳定
标识，天然适配多工具 skill（修 base 按 intent 的假阴/假阳：member_query 漏校验、
revenue_query 命中 manager.overview 被误杀）。
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, RootModel


# ── #11 营收统计 /api/manager/revenue-stats ───────────────────
# data 内层（_enrich_fen_fields 会另加 *_yuan 字符串字段，Pydantic 默认忽略 extra）。

class SalesByTypeItem(BaseModel):
    """`sales_by_type` / `expend_by_type` 单项（按业务类型汇总）。"""
    business_type_id: str
    business_type_name: str
    amount: int
    transaction_count: int


class RevenueStatsOut(BaseModel):
    """店长端 #11 营收统计 data 内层。

    require 收入/支出/净营收三个金额汇总（恒在、单位分）；分时段明细 `sales_by_type`
    / `expend_by_type` 放宽成 list[dict]（子项形态见 SalesByTypeItem，但不强校验，
    防上游加字段误杀）。
    """
    sales_amount: int
    expend_amount: int
    net_revenue: int
    sales_count: Optional[int] = None
    expend_count: Optional[int] = None
    business_type_count: Optional[int] = None
    sales_by_type: list[dict[str, Any]] = []
    expend_by_type: list[dict[str, Any]] = []


# ── #9 当班概况 /api/manager/current-shift-summary ─────────────

class ShiftSummaryOut(BaseModel):
    """店长端 #9 当前班次汇总 data 内层。

    四个汇总块（结算/收入分类/支付渠道/支付来源）是该接口的稳定骨架，require 之；
    `current_shifts` 班次列表与 `shift_count` 放宽（无进行中班次时可能为空/缺）。
    """
    settlement_summary: dict[str, Any]
    income_summary: dict[str, Any]
    channel_summary: dict[str, Any]
    payment_source_summary: dict[str, Any]
    shift_count: Optional[int] = None
    current_shifts: list[dict[str, Any]] = []


# ── #12 会员等级统计 /api/manager/member-level-stats ───────────

class MemberLevelsOut(BaseModel):
    """店长端 #12 会员等级统计 data 内层。

    注意：真实字段是 `total_member_count`（不是理想契约里的 `total`）。
    """
    total_member_count: int
    new_member_count: int
    levels: list[dict[str, Any]]


# ── #13 会员充值排行 /api/manager/member-recharge-ranking ──────

class RechargeRankOut(BaseModel):
    """店长端 #13 会员充值排行 data 内层。

    注意：真实字段是 `rankings`（不是理想契约里的 `top`）、`range_type`（不是 `range`）。
    """
    total_recharge_amount: int
    recharge_user_count: int
    total_recharge_count: Optional[int] = None
    rankings: list[dict[str, Any]]


# ── #5 订单列表 /api/order/list ───────────────────────────────
# 注意两点真实形态：
#   1. data 是**裸数组**（不是 {orders: [...]}）→ 用 RootModel 校验列表本身；
#   2. order.list 的 _format_prices 会把 *_price 从分**替换**成 "元"字符串
#      （与 manager 的 _enrich 只"新增" *_yuan 不同），故 total_price 等不强校验类型。

class OrderListItem(BaseModel):
    """订单列表单项：只 require 稳定标识 `order_code` / `order_status`；
    金额字段被 _format_prices 转成"元"字符串，明细 goods/packages 放宽。"""
    order_code: str
    order_status: int
    goods: list[dict[str, Any]] = []
    packages: list[dict[str, Any]] = []


class OrderListOut(RootModel[list[OrderListItem]]):
    """data 顶层就是订单数组（含空数组）。"""
    pass


# ── 知识库 knowledge.retrieve（无 {code,msg,data} 包裹）─────────

class KnowledgeOut(BaseModel):
    """knowledge_rag._normalize_chunks 直接返回 {chunks, total}（非上游包裹形态）。

    注意：理想契约里的 {steps, references} 与真实形态完全不符，已纠正。
    """
    chunks: list[dict[str, Any]]
    total: int


# 按 tool_name 映射（工具名见各 tool 的 @register_tool）。
# 原则：仅映射"schema 已确认匹配真实返回形态"的工具；其余不映射 = 放行（保守，不误杀）。
SCHEMA_BY_TOOL: dict[str, type[BaseModel]] = {
    "manager.revenue":       RevenueStatsOut,
    "manager.shift":         ShiftSummaryOut,
    "manager.member_levels": MemberLevelsOut,
    "manager.recharge_rank": RechargeRankOut,
    "order.list":            OrderListOut,
    "knowledge.retrieve":    KnowledgeOut,
    # 未映射（放行，待按真实输出补 schema 后再加）：
    #   manager.overview / manager.health / order.detail / order.calc_price
    #   goods.categories / goods.list / goods.stock / goods.stock_by_name
}
