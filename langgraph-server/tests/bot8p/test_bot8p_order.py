"""bot8p.tools.order 单元测试。"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from apps.bot8p.tools.order import _format_prices, _require
from engine.tool_registry import BusinessError


# ── 纯函数测试 ───────────────────────────────────────────────


class TestFormatPrices:
    def test_sale_price(self):
        result = _format_prices({"sale_price": 500})
        assert result["sale_price"] == "5.00元"

    def test_total_amount(self):
        result = _format_prices({"total_amount": 1500})
        assert result["total_amount"] == "15.00元"

    def test_nested(self):
        result = _format_prices({"items": [{"sale_price": 300}, {"sale_price": 700}]})
        assert result["items"][0]["sale_price"] == "3.00元"
        assert result["items"][1]["sale_price"] == "7.00元"

    def test_non_price_field_untouched(self):
        result = _format_prices({"name": "可乐", "id": 1})
        assert result == {"name": "可乐", "id": 1}


class TestRequire:
    def test_raises_on_missing(self):
        with pytest.raises(BusinessError, match="缺少必填参数"):
            _require({}, "order_code")

    def test_raises_on_empty(self):
        with pytest.raises(BusinessError, match="缺少必填参数"):
            _require({"order_code": ""}, "order_code")

    def test_passes_on_present(self):
        _require({"order_code": "OC001"}, "order_code")


# ── 工具函数集成测试 ─────────────────────────────────────────


class TestOrderTools:
    @pytest.mark.asyncio
    async def test_calc_price_strips_llm_fields(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": {"total_amount": 1500}}
        with patch("apps.bot8p.tools.order._site_id", return_value="s1"):
            from apps.bot8p.tools.order import order_calc_price
            args = {"goods": [{"goods_id": "g1", "count": 1}], "client_id": "c1", "shift_id": "s1", "user_card_md5": "xxx"}
            await order_calc_price(args, MagicMock())
            body = mock_auth_request.call_args[1].get("json") or mock_auth_request.call_args[0][4]
            assert "client_id" not in body
            assert "shift_id" not in body
            assert body["site_id"] == "s1"

    @pytest.mark.asyncio
    async def test_list_default_limit(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": []}
        with patch("apps.bot8p.tools.order._site_id", return_value="s1"):
            from apps.bot8p.tools.order import order_list
            await order_list({}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["limit"] == 10

    @pytest.mark.asyncio
    async def test_list_max_limit(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": []}
        with patch("apps.bot8p.tools.order._site_id", return_value="s1"):
            from apps.bot8p.tools.order import order_list
            await order_list({"limit": 100}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["limit"] == 50

    @pytest.mark.asyncio
    async def test_list_invalid_limit(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": []}
        with patch("apps.bot8p.tools.order._site_id", return_value="s1"):
            from apps.bot8p.tools.order import order_list
            await order_list({"limit": "abc"}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["limit"] == 10

    @pytest.mark.asyncio
    async def test_detail_passes_order_code(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.order._site_id", return_value="s1"):
            from apps.bot8p.tools.order import order_detail
            await order_detail({"order_code": "OC001"}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["order_code"] == "OC001"

    @pytest.mark.asyncio
    async def test_detail_missing_code_raises(self, mock_auth_request):
        with patch("apps.bot8p.tools.order._site_id", return_value="s1"):
            from apps.bot8p.tools.order import order_detail
            with pytest.raises(BusinessError):
                await order_detail({}, MagicMock())
