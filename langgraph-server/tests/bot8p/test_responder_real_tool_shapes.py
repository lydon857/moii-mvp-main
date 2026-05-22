"""PR156 P1：用**真实工具返回形态**端到端跑 responder schema 守卫。

feiyu9090 review 关注点：旧测试直接喂 schema 期望的内层结构，绕过了工具真实的
``{code,msg,data}`` 上游包裹 + handler 的金额 enrich，导致"测试绿但线上误杀"。

本文件构造**贴近线上**的工具返回：
  1. 以 `docs/店长端 API.md` 记录的真实字段构造上游原始包裹；
  2. 跑真实 handler 的金额加工（manager 的 `_enrich_fen_fields`、order 的
     `_format_prices`）——这正是线上 data 经过的变换；
  3. 模拟 agent_results[].result.tool_calls 结构；
  4. 全程跑 collect_tool_results → validate_tool_outputs → responder_post_hook，
     断言**正常返回不被误杀**、坏形态仍被拦。
"""
from __future__ import annotations

import pytest

from apps.bot8p.responder import (
    collect_tool_results,
    validate_tool_outputs,
    responder_post_hook,
)
from apps.bot8p.tools.manager import _enrich_fen_fields
from apps.bot8p.tools.order import _format_prices


# ── 测试夹具：构造贴近线上的工具返回 ──────────────────────────

def _enveloped(inner: object) -> dict:
    """上游统一包裹 {code, msg, data}。"""
    return {"code": 200, "msg": "success", "data": inner}


def _agent_results(tool: str, handler_ret: object) -> list[dict]:
    """模拟 v8.1 多 Agent：工具结果落在 agent_results[].result.tool_calls。"""
    return [{
        "intent": "x",
        "result": {
            "answer": "",
            "success": True,
            "tool_calls": [{"tool": tool, "args": {}, "result": {"success": True, "data": handler_ret}}],
        },
    }]


def _pipeline_ok(tool: str, handler_ret: object) -> bool:
    """走完整守卫通路，返回 validate_tool_outputs 结论。"""
    return validate_tool_outputs(collect_tool_results(_agent_results(tool, handler_ret)))


# 真实上游原始 data（单位分、未 enrich），按 API.md 字段拼。

_RAW_REVENUE = {
    "site_id": "wb001", "range_type": "today",
    "start_datetime": "2026-05-22 00:00:00", "end_datetime": "2026-05-22 23:59:59",
    "sales_amount": 1234500, "expend_amount": 5000, "net_revenue": 1229500,
    "sales_count": 87, "expend_count": 2, "business_type_count": 3,
    "sales_by_type": [
        {"business_type_id": "1", "business_type_name": "网费", "amount": 900000, "transaction_count": 60},
        {"business_type_id": "2", "business_type_name": "商品", "amount": 334500, "transaction_count": 27},
    ],
    "expend_by_type": [
        {"business_type_id": "9", "business_type_name": "退款", "amount": 5000, "transaction_count": 2},
    ],
}

_RAW_SHIFT = {
    "site_id": "wb001", "shift_count": 1,
    "current_shifts": [{
        "shift_id": "SH20260522", "cashier_id": "C1", "operator": "张三",
        "operator_id": "op1", "next_operator": None, "shift_second_num": 28800,
        "shift_date_time": "2026-05-22 08:00:00", "create_date_time": "2026-05-22 08:00:00",
        "note": "", "order_sn": None,
    }],
    "settlement_summary": {
        "current_shift_revenue_amount": 500000,
        "current_shift_actual_paid_amount": 480000,
        "previous_shift_carryover_amount": 10000,
        "current_shift_carryover_amount": 20000,
        "submitted_cash_amount": 460000,
    },
    "income_summary": {
        "internet_fee_amount": 300000, "merchandise_amount": 150000,
        "quda_group_buy_amount": 0, "douyin_tuangou_amount": 50000,
        "coupon_amount": 0, "seat_reservation_amount": 0, "zulin_amount": 0,
        "staff_tip_amount": 0, "other_income_amount": 0,
    },
    "channel_summary": {
        "cash_amount": 100000, "online_amount": 350000,
        "third_party_channel_amount": 50000, "member_account_amount": 0,
    },
    "payment_source_summary": {
        "cashier_amount": 200000, "client_amount": 150000, "robot_amount": 100000,
        "mobile_app_amount": 50000, "official_account_amount": 0, "quda_amount": 0,
        "alipay_mini_program_amount": 0, "wechat_mini_program_amount": 0,
    },
}

_RAW_MEMBER_LEVELS = {
    "site_id": "wb001", "range_type": "month",
    "start_datetime": "2026-05-01 00:00:00", "end_datetime": "2026-05-31 23:59:59",
    "total_member_count": 320, "new_member_count": 18,
    "levels": [
        {"account_level": 1, "level_name": "普通", "total_member_count": 200, "new_member_count": 10},
        {"account_level": 2, "level_name": "白银", "total_member_count": 90, "new_member_count": 6},
        {"account_level": 3, "level_name": "黄金", "total_member_count": 30, "new_member_count": 2},
    ],
}

_RAW_RECHARGE_RANK = {
    "site_id": "wb001", "range_type": "month",
    "start_datetime": "2026-05-01 00:00:00", "end_datetime": "2026-05-31 23:59:59",
    "limit": 10, "recharge_user_count": 42,
    "total_recharge_amount": 8800000, "total_recharge_count": 95,
    "rankings": [
        {"rank": 1, "user_id": 1001, "user_name": "王五", "card_no": "C0001",
         "user_card_last6": "123456", "account_level": 3, "level_name": "黄金",
         "recharge_amount": 1500000, "recharge_count": 5, "last_recharge_datetime": "2026-05-20 19:00:00"},
        {"rank": 2, "user_id": 1002, "user_name": "赵六", "card_no": None,
         "user_card_last6": None, "account_level": 2, "level_name": "白银",
         "recharge_amount": 1200000, "recharge_count": 4, "last_recharge_datetime": "2026-05-18 21:00:00"},
    ],
}

_RAW_ORDER_LIST = [
    {"order_code": "ORD20260522001", "order_status": 2, "total_price": 12800,
     "pay_time": "2026-05-22 12:30:00", "user_name": "张三",
     "goods": [{"goods_id": 10, "goods_name": "可乐", "goods_images": None,
                "price_id": 1, "num": 2, "sale_price": 500, "total_price": 1000}],
     "packages": [{"package_id": "P1", "package_name": "网费套餐", "num": 1,
                   "total_price": 11800, "goods": []}]},
    {"order_code": "ORD20260522002", "order_status": 1, "total_price": 600,
     "pay_time": None, "user_name": None,
     "goods": [{"goods_id": 11, "goods_name": "薯片", "goods_images": None,
                "price_id": 2, "num": 1, "sale_price": 600, "total_price": 600}],
     "packages": []},
]

_RAW_KNOWLEDGE = {
    "chunks": [
        {"content": "包夜计费规则：22:00-次日8:00 统一 30 元。", "score": 0.91, "source": "计费规则.md"},
        {"content": "团购券核销需在前台扫码。", "score": 0.82, "source": "团购.md"},
    ],
    "total": 2,
}


# ── manager.* / order.list：上游包裹 + 真实 enrich → 守卫应通过 ─

def test_revenue_real_enriched_pipeline_passes():
    enriched = _enrich_fen_fields(_RAW_REVENUE)
    handler_ret = _enveloped(enriched)
    assert _pipeline_ok("manager.revenue", handler_ret) is True
    # enrich 确实加了 *_yuan（extra 字段被 schema 忽略，不影响校验）
    assert enriched["sales_amount_yuan"] == "12345.00元"


def test_shift_real_enriched_pipeline_passes():
    enriched = _enrich_fen_fields(_RAW_SHIFT)
    assert _pipeline_ok("manager.shift", _enveloped(enriched)) is True
    assert enriched["settlement_summary"]["current_shift_revenue_amount_yuan"] == "5000.00元"


def test_member_levels_real_pipeline_passes():
    enriched = _enrich_fen_fields(_RAW_MEMBER_LEVELS)
    assert _pipeline_ok("manager.member_levels", _enveloped(enriched)) is True


def test_recharge_rank_real_enriched_pipeline_passes():
    enriched = _enrich_fen_fields(_RAW_RECHARGE_RANK)
    assert _pipeline_ok("manager.recharge_rank", _enveloped(enriched)) is True
    assert enriched["total_recharge_amount_yuan"] == "88000.00元"
    assert enriched["rankings"][0]["recharge_amount_yuan"] == "15000.00元"


def test_order_list_real_formatted_pipeline_passes():
    """order.list：裸数组 + _format_prices 把 *_price 转成元字符串，守卫应通过。"""
    formatted = _format_prices(_RAW_ORDER_LIST)
    assert _pipeline_ok("order.list", _enveloped(formatted)) is True
    # _format_prices 是"替换"语义：total_price 变成元字符串
    assert formatted[0]["total_price"] == "128.00元"
    assert formatted[0]["goods"][0]["sale_price"] == "5.00元"


def test_knowledge_real_shape_pipeline_passes():
    """knowledge.retrieve 不走上游包裹，直接 {chunks,total}。"""
    assert _pipeline_ok("knowledge.retrieve", _RAW_KNOWLEDGE) is True


# ── 端到端 responder_post_hook：正常返回透传，不被误杀 ─────────

@pytest.mark.asyncio
async def test_post_hook_real_revenue_not_falsely_rejected():
    handler_ret = _enveloped(_enrich_fen_fields(_RAW_REVENUE))
    tool_results = collect_tool_results(_agent_results("manager.revenue", handler_ret))
    state = {"intent": "revenue_query", "response": "今日营收 12345.00 元。", "tool_results": tool_results}
    out = await responder_post_hook(state)
    # 修复前：会被替换成"数据格式异常，请稍后再试。"
    assert out["response"] == "今日营收 12345.00 元。"


@pytest.mark.asyncio
async def test_post_hook_real_order_list_not_falsely_rejected():
    handler_ret = _enveloped(_format_prices(_RAW_ORDER_LIST))
    tool_results = collect_tool_results(_agent_results("order.list", handler_ret))
    state = {"intent": "order_query", "response": "最近 2 笔订单已为您列出。", "tool_results": tool_results}
    out = await responder_post_hook(state)
    assert out["response"] == "最近 2 笔订单已为您列出。"


@pytest.mark.asyncio
async def test_post_hook_still_rejects_genuinely_broken_shape():
    """真坏形态（缺核心字段）仍要被拦，守卫不能形同虚设。"""
    handler_ret = _enveloped({"unexpected": "garbage"})
    tool_results = collect_tool_results(_agent_results("manager.revenue", handler_ret))
    state = {"intent": "revenue_query", "response": "今日营收 12345.00 元。", "tool_results": tool_results}
    out = await responder_post_hook(state)
    assert out["response"] == "数据格式异常，请稍后再试。"


# ── 多工具混合（insight_query 常并发多 manager 工具）──────────

def test_mixed_multi_tool_results_all_real_shapes_pass():
    ar = [{
        "intent": "insight_query",
        "result": {"answer": "", "success": True, "tool_calls": [
            {"tool": "manager.revenue", "args": {}, "result": {"success": True, "data": _enveloped(_enrich_fen_fields(_RAW_REVENUE))}},
            {"tool": "manager.member_levels", "args": {}, "result": {"success": True, "data": _enveloped(_enrich_fen_fields(_RAW_MEMBER_LEVELS))}},
            # 未映射工具：放行
            {"tool": "manager.overview", "args": {}, "result": {"success": True, "data": _enveloped({"online_users": 50})}},
        ]},
    }]
    assert validate_tool_outputs(collect_tool_results(ar)) is True


def test_mixed_one_broken_among_real_fails():
    """混合里只要一条真坏，整体判失败（守卫逐条）。"""
    ar = [{
        "intent": "insight_query",
        "result": {"answer": "", "success": True, "tool_calls": [
            {"tool": "manager.revenue", "args": {}, "result": {"success": True, "data": _enveloped(_enrich_fen_fields(_RAW_REVENUE))}},
            {"tool": "manager.member_levels", "args": {}, "result": {"success": True, "data": _enveloped({"broken": True})}},
        ]},
    }]
    assert validate_tool_outputs(collect_tool_results(ar)) is False
