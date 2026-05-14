"""bot8p.tools.manager 单元测试。"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from apps.bot8p.tools.manager import _enrich_fen_fields


# ── _enrich_fen_fields 纯函数测试 ────────────────────────────


class TestEnrichFenFields:
    def test_amount_suffix(self):
        result = _enrich_fen_fields({"revenue_amount": 500})
        assert result["revenue_amount"] == 500
        assert result["revenue_amount_yuan"] == "5.00元"

    def test_fen_suffix(self):
        result = _enrich_fen_fields({"total_revenue_fen": 1000})
        assert result["total_revenue_yuan"] == "10.00元"
        assert "total_revenue_fen" in result

    def test_extra_key_net_revenue(self):
        result = _enrich_fen_fields({"net_revenue": 200})
        assert result["net_revenue_yuan"] == "2.00元"

    def test_nested(self):
        data = {"level1": {"level2": {"sales_amount": 300}}}
        result = _enrich_fen_fields(data)
        assert result["level1"]["level2"]["sales_amount_yuan"] == "3.00元"

    def test_list(self):
        data = [{"amount": 100}, {"amount": 200}]
        result = _enrich_fen_fields(data)
        assert result[0]["amount"] == 100
        assert result[1]["amount"] == 200

    def test_bool_not_treated_as_number(self):
        result = _enrich_fen_fields({"active": True})
        assert "active_yuan" not in result

    def test_non_amount_preserved(self):
        result = _enrich_fen_fields({"name": "test", "count": 5})
        assert result == {"name": "test", "count": 5}

    def test_passthrough_non_dict(self):
        assert _enrich_fen_fields("string") == "string"
        assert _enrich_fen_fields(42) == 42
        assert _enrich_fen_fields(None) is None


# ── 工具函数集成测试（mock auth_request）──────────────────────


class TestManagerTools:
    @pytest.mark.asyncio
    async def test_health_calls_correct_path(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import manager_health
            await manager_health({}, MagicMock())
            call_args = mock_auth_request.call_args
            assert call_args[0][3] == "/api/manager/health"

    @pytest.mark.asyncio
    async def test_shift_enriches_data(self, mock_auth_request):
        mock_auth_request.return_value = {
            "code": 200,
            "data": {"settlement_summary": {"current_shift_revenue_amount": 50000}},
        }
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import shift_summary
            result = await shift_summary({}, MagicMock())
            assert result["data"]["settlement_summary"]["current_shift_revenue_amount_yuan"] == "500.00元"

    @pytest.mark.asyncio
    async def test_revenue_default_today(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import revenue_stats
            await revenue_stats({}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params.get("range_type") == "today"

    @pytest.mark.asyncio
    async def test_revenue_custom_missing_dates_falls_back(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import revenue_stats
            await revenue_stats({"range_type": "custom"}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["range_type"] == "today"

    @pytest.mark.asyncio
    async def test_revenue_invalid_range_falls_back(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import revenue_stats
            await revenue_stats({"range_type": "invalid"}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["range_type"] == "today"

    @pytest.mark.asyncio
    async def test_recharge_rank_default_limit(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import recharge_ranking
            await recharge_ranking({}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["limit"] == 10

    @pytest.mark.asyncio
    async def test_recharge_rank_custom_limit(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import recharge_ranking
            await recharge_ranking({"limit": 50}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["limit"] == 50

    @pytest.mark.asyncio
    async def test_store_overview_calls_correct_path(self, mock_auth_request):
        """store_overview 调用 /api/manager/store-overview 并 enrich fen fields。"""
        mock_auth_request.return_value = {
            "code": 200,
            "data": {"online_users": 10, "total_amount": 5000},
        }
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import store_overview
            result = await store_overview({}, MagicMock())
            call_args = mock_auth_request.call_args
            assert call_args[0][3] == "/api/manager/store-overview"
            assert result["data"]["total_amount_yuan"] == "50.00元"

    @pytest.mark.asyncio
    async def test_member_levels_default_month(self, mock_auth_request):
        """member_levels 默认 range_type=month。"""
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import member_levels
            await member_levels({}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["range_type"] == "month"

    @pytest.mark.asyncio
    async def test_member_levels_custom_range(self, mock_auth_request):
        """member_levels custom range 传 start/end dates。"""
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import member_levels
            await member_levels(
                {"range_type": "custom", "start_datetime": "2026-01-01 00:00:00", "end_datetime": "2026-01-31 23:59:59"},
                MagicMock(),
            )
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["range_type"] == "custom"
            assert params["start_datetime"] == "2026-01-01 00:00:00"

    @pytest.mark.asyncio
    async def test_recharge_rank_custom_range(self, mock_auth_request):
        """recharge_ranking custom range 传 start/end dates。"""
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import recharge_ranking
            await recharge_ranking(
                {"range_type": "custom", "start_datetime": "2026-01-01 00:00:00", "end_datetime": "2026-01-31 23:59:59"},
                MagicMock(),
            )
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["range_type"] == "custom"
            assert params["start_datetime"] == "2026-01-01 00:00:00"

    @pytest.mark.asyncio
    async def test_revenue_custom_with_dates(self, mock_auth_request):
        """revenue custom range 有效日期时不 fallback。"""
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.manager._site_id", return_value="s1"):
            from apps.bot8p.tools.manager import revenue_stats
            await revenue_stats(
                {"range_type": "custom", "start_datetime": "2026-01-01 00:00:00", "end_datetime": "2026-01-31 23:59:59"},
                MagicMock(),
            )
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["range_type"] == "custom"
            assert params["start_datetime"] == "2026-01-01 00:00:00"


# ── _enrich_fen_fields 边界值测试 ────────────────────────────


class TestEnrichFenFieldsBoundary:
    def test_bool_with_amount_suffix(self):
        """bool 值的 key 以 _amount 结尾 → 不应生成 _yuan。"""
        result = _enrich_fen_fields({"total_amount": True})
        assert "total_amount_yuan" not in result
        assert result["total_amount"] is True

    def test_zero_value(self):
        """0 值应正常转换为 0.00 元。"""
        result = _enrich_fen_fields({"total_amount": 0})
        assert result["total_amount_yuan"] == "0.00元"
