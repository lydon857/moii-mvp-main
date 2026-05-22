"""schema 守卫单测——按**真实上游业务内层形态**校验（PR156 P1 修正）。

⚠️ 2026-05-22：原测试用理想契约形态（{amount,time_range} / {total,levels} /
{range,top}），与真实上游返回对不上，等于"测着假数据通过假 schema"。本文件改用
`docs/店长端 API.md` 记录的真实内层字段（sales_amount / total_member_count /
rankings …），并验证理想契约的旧形态会被**拒绝**（回归保护）。
"""
from apps.bot8p.skills.schemas import (
    SCHEMA_BY_TOOL,
    RevenueStatsOut,
    ShiftSummaryOut,
    MemberLevelsOut,
    RechargeRankOut,
    OrderListOut,
    KnowledgeOut,
)
from apps.bot8p.responder import validate_tool_outputs


# ── 真实内层最小可过样例 ──────────────────────────────────────

def test_revenue_real_inner_shape_validates():
    RevenueStatsOut.model_validate({
        "sales_amount": 123400, "expend_amount": 0, "net_revenue": 123400,
        "sales_count": 5, "expend_count": 0, "business_type_count": 2,
        "sales_by_type": [], "expend_by_type": [],
    })


def test_shift_real_inner_shape_validates():
    ShiftSummaryOut.model_validate({
        "settlement_summary": {"current_shift_revenue_amount": 50000},
        "income_summary": {"internet_fee_amount": 30000},
        "channel_summary": {"cash_amount": 10000},
        "payment_source_summary": {"cashier_amount": 10000},
        "shift_count": 1, "current_shifts": [{"shift_id": "sh1"}],
    })


def test_member_levels_real_inner_shape_validates():
    MemberLevelsOut.model_validate({
        "total_member_count": 120, "new_member_count": 8,
        "levels": [{"account_level": 1, "level_name": "银", "total_member_count": 80}],
    })


def test_recharge_rank_real_inner_shape_validates():
    RechargeRankOut.model_validate({
        "total_recharge_amount": 500000, "recharge_user_count": 3,
        "total_recharge_count": 5,
        "rankings": [{"rank": 1, "user_id": 1, "user_name": "A", "recharge_amount": 300000}],
    })


def test_order_list_is_bare_array_rootmodel():
    """order.list 的 data 是裸数组（不是 {orders:[...]}）。"""
    OrderListOut.model_validate([
        {"order_code": "O1", "order_status": 2, "goods": [], "packages": []},
    ])
    OrderListOut.model_validate([])  # 空订单列表也合法


def test_knowledge_real_shape_chunks_total():
    """knowledge.retrieve 返回 {chunks,total}，不是 {steps,references}。"""
    KnowledgeOut.model_validate({
        "chunks": [{"content": "计费规则…", "score": 0.9, "source": "计费.md"}],
        "total": 1,
    })


# ── 旧理想契约形态必须被拒（回归保护，防 schema 退回理想契约）─────

def test_idealized_revenue_shape_now_rejected():
    """旧 {amount,time_range} 不再被 RevenueStatsOut 接受（缺 sales_amount 等）。"""
    ok = validate_tool_outputs([
        {"tool": "manager.revenue",
         "data": {"amount": 1234.5, "time_range": {"start": "x", "end": "y"}}},
    ])
    assert ok is False


def test_idealized_member_shapes_now_rejected():
    """旧 {total,levels} / {range,top} 不再通过。"""
    assert validate_tool_outputs([
        {"tool": "manager.member_levels", "data": {"total": 3, "levels": []}},
    ]) is False
    assert validate_tool_outputs([
        {"tool": "manager.recharge_rank", "data": {"range": "month", "top": []}},
    ]) is False


# ── 映射键 / 放行行为 ─────────────────────────────────────────

def test_keys_are_tool_names_not_intents():
    # 回归：键必须是工具名（含 '.'），不能再退回 member_query_levels 这种意图拆分键
    assert all("." in k for k in SCHEMA_BY_TOOL)
    assert "manager.member_levels" in SCHEMA_BY_TOOL
    assert "manager.recharge_rank" in SCHEMA_BY_TOOL


def test_unmapped_tool_passes_through():
    """多工具 skill 的未映射工具放行（修 base 的假阳性误杀，如 revenue + overview）"""
    assert validate_tool_outputs([{"tool": "manager.overview", "data": {"anything": 1}}]) is True


def test_member_query_two_tools_each_validated_real_shapes():
    """member_query 的两个工具各自按**真实形态**校验。"""
    ok = validate_tool_outputs([
        {"tool": "manager.member_levels",
         "data": {"total_member_count": 3, "new_member_count": 1,
                  "levels": [{"account_level": 1, "level_name": "金"}]}},
        {"tool": "manager.recharge_rank",
         "data": {"total_recharge_amount": 100, "recharge_user_count": 1,
                  "rankings": [{"rank": 1, "user_id": 9, "user_name": "A", "recharge_amount": 100}]}},
    ])
    assert ok is True


def test_bad_shape_rejected():
    assert validate_tool_outputs([{"tool": "manager.member_levels", "data": {"wrong": 1}}]) is False
