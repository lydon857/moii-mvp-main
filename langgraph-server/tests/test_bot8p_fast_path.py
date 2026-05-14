"""bot8p.fast_path 单元测试。"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from apps.bot8p.fast_path import (
    _is_correction_or_multi,
    _resolve_args,
    _render_template,
    _summarize_default,
    build_audit_state,
    FastPathHit,
)


# ── 纯函数测试 ───────────────────────────────────────────────


class TestIsCorrectionOrMulti:
    def test_correction_keyword_long(self):
        assert _is_correction_or_multi("不是，我说的是当班收入") is True

    def test_correction_keyword_short(self):
        assert _is_correction_or_multi("不是") is False

    def test_correction_short_boundary(self):
        """3-5 字符含纠正关键词 → False（不够长不算纠正）。"""
        assert _is_correction_or_multi("不是吗") is False  # 3 chars

    def test_correction_exact_boundary(self):
        """7 字符含纠正关键词 → True（len > 6 刚好满足）。"""
        assert _is_correction_or_multi("不是啊这个好吧") is True  # 7 chars

    def test_correction_5chars_returns_false(self):
        """5 字符含纠正关键词 → False（长度 < 6 阈值）。杀死变异 len>=6 → len>=5。"""
        assert _is_correction_or_multi("不是你说的") is False  # 5 chars

    def test_multi_two_keywords_long(self):
        assert _is_correction_or_multi("再帮我看看顺便查一下营收还有会员") is True

    def test_multi_one_keyword(self):
        assert _is_correction_or_multi("再看看营收") is False


class TestResolveArgs:
    def test_msg_substitution(self):
        result = _resolve_args({"q": "$msg"}, {}, "当班收入")
        assert result["q"] == "当班收入"

    def test_ctx_substitution(self):
        result = _resolve_args({"sid": "$site_id"}, {"site_id": "s1"}, "")
        assert result["sid"] == "s1"

    def test_literal_preserved(self):
        result = _resolve_args({"n": 42}, {}, "")
        assert result["n"] == 42


class TestRenderTemplate:
    def test_simple(self):
        result = _render_template("营收 {data.sales}", {"sales": "100元"}, {})
        assert result == "营收 100元"

    def test_missing_field(self):
        result = _render_template("{data.missing}", {}, {})
        assert result == "{data.missing}"

    def test_nested_path(self):
        result = _render_template("{data.settlement.revenue}", {"settlement": {"revenue": "50元"}}, {})
        assert result == "50元"

    def test_dict_value_json(self):
        result = _render_template("{data.items}", {"items": [{"a": 1}]}, {})
        assert "[{" in result


class TestSummarizeDefault:
    def test_order_list(self):
        result = _summarize_default("order.list", [{"id": 1}, {"id": 2}, {"id": 3}])
        assert "3 条" in result

    def test_shift(self):
        data = {
            "settlement_summary": {
                "current_shift_revenue_amount_yuan": "100.00元",
                "previous_shift_carryover_amount_yuan": "50.00元",
                "current_shift_carryover_amount_yuan": "80.00元",
                "submitted_cash_amount_yuan": "20.00元",
            }
        }
        result = _summarize_default("manager.shift", data)
        assert "100.00元" in result

    def test_revenue(self):
        data = {"sales_amount_yuan": "500.00元", "net_revenue_yuan": "480.00元", "range_type": "today", "sales_count": 10}
        result = _summarize_default("manager.revenue", data)
        assert "500.00元" in result

    def test_overview(self):
        data = {"online_users": 25, "empty_seats": 75, "seat_occupancy_rate_percent": 25}
        result = _summarize_default("manager.overview", data)
        assert "25" in result

    def test_fallback(self):
        result = _summarize_default("unknown.tool", {"random": "data"})
        assert "已查到" in result

    def test_with_label(self):
        result = _summarize_default("order.list", [{"id": 1}], label="未完成")
        assert "未完成" in result


class TestBuildAuditState:
    def test_structure(self):
        hit = FastPathHit(
            intent="shift_report",
            reply="test reply",
            tool_name="manager.shift",
            args={},
            result={"success": True},
            latency_ms=100,
        )
        state = build_audit_state(hit, "site-001")
        assert state["site_id"] == "site-001"
        assert "agent_results" in state
        assert state["agent_results"][0]["result"]["tool_calls"][0]["tool"] == "manager.shift"


# ── try_fast_path 集成测试 ───────────────────────────────────


class TestTryFastPath:
    @pytest.mark.asyncio
    async def test_hit(self):
        with (
            patch("apps.bot8p.fast_path.list_skills", return_value=["shift_report"]),
            patch("apps.bot8p.fast_path.load_fast_paths", return_value=[
                {"keywords": ["交班"], "tool": "manager.shift", "args": {}}
            ]),
            patch("apps.bot8p.fast_path.execute_tool", new_callable=AsyncMock, return_value={
                "success": True, "data": {"settlement_summary": {"current_shift_revenue_amount_yuan": "100元"}}
            }),
        ):
            from apps.bot8p.fast_path import try_fast_path
            result = await try_fast_path("交班", {"site_id": "s1"})
            assert result is not None
            assert result.tool_name == "manager.shift"

    @pytest.mark.asyncio
    async def test_miss_no_keywords(self):
        with (
            patch("apps.bot8p.fast_path.list_skills", return_value=["shift_report"]),
            patch("apps.bot8p.fast_path.load_fast_paths", return_value=[
                {"keywords": ["交班"], "tool": "manager.shift", "args": {}}
            ]),
        ):
            from apps.bot8p.fast_path import try_fast_path
            result = await try_fast_path("今天天气怎么样")
            assert result is None

    @pytest.mark.asyncio
    async def test_correction_skipped(self):
        from apps.bot8p.fast_path import try_fast_path
        result = await try_fast_path("不是，我说的是当班收入")
        assert result is None

    @pytest.mark.asyncio
    async def test_tool_failure_returns_none(self):
        with (
            patch("apps.bot8p.fast_path.list_skills", return_value=["shift_report"]),
            patch("apps.bot8p.fast_path.load_fast_paths", return_value=[
                {"keywords": ["交班"], "tool": "manager.shift", "args": {}}
            ]),
            patch("apps.bot8p.fast_path.execute_tool", new_callable=AsyncMock, return_value={
                "success": False, "error": "upstream down"
            }),
        ):
            from apps.bot8p.fast_path import try_fast_path
            result = await try_fast_path("交班")
            assert result is None

    @pytest.mark.asyncio
    async def test_empty_query(self):
        from apps.bot8p.fast_path import try_fast_path
        result = await try_fast_path("")
        assert result is None
