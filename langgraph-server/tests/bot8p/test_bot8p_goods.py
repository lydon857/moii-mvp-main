"""bot8p.tools.goods 单元测试。"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


class TestGoodsTools:
    @pytest.mark.asyncio
    async def test_categories_calls_correct_path(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": []}
        with patch("apps.bot8p.tools.goods._site_id", return_value="s1"):
            from apps.bot8p.tools.goods import goods_categories
            await goods_categories({}, MagicMock())
            call_args = mock_auth_request.call_args
            assert call_args[0][3] == "/api/goods/categories"

    @pytest.mark.asyncio
    async def test_stock_passes_goods_id(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.goods._site_id", return_value="s1"):
            from apps.bot8p.tools.goods import goods_stock
            # goods_id 必须是整数（PR-3.3 起严格校验，拒绝中文名 / 字符串 id）
            await goods_stock({"goods_id": 1001}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["goods_id"] == 1001

    @pytest.mark.asyncio
    async def test_stock_rejects_none_goods_id(self, mock_auth_request):
        """[mypy P0] goods_id 为 None（LLM 漏传）时必须抛 BusinessError、不发 HTTP。

        特征测试：锁定「None/缺失 goods_id → BusinessError」行为，
        保护 goods.py:61 的类型安全改动不改变运行期语义。
        """
        from engine.tool_registry import BusinessError
        with patch("apps.bot8p.tools.goods._site_id", return_value="s1"):
            from apps.bot8p.tools.goods import goods_stock
            with pytest.raises(BusinessError):
                await goods_stock({"goods_id": None}, MagicMock())
            with pytest.raises(BusinessError):
                await goods_stock({}, MagicMock())  # 完全缺失 goods_id
            mock_auth_request.assert_not_called()

    @pytest.mark.asyncio
    async def test_stock_optional_params(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": {}}
        with patch("apps.bot8p.tools.goods._site_id", return_value="s1"):
            from apps.bot8p.tools.goods import goods_stock
            await goods_stock({"goods_id": 1, "type_id": "t1", "warehouse_id": "w1"}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["type_id"] == "t1"
            assert params["warehouse_id"] == "w1"

    @pytest.mark.asyncio
    async def test_list_passes_category_id(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": []}
        with patch("apps.bot8p.tools.goods._site_id", return_value="s1"):
            from apps.bot8p.tools.goods import goods_list
            await goods_list({"category_id": "c001"}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["category_id"] == "c001"

    @pytest.mark.asyncio
    async def test_list_formats_sale_price(self, mock_auth_request):
        mock_auth_request.return_value = {
            "code": 200,
            "data": [{"name": "可乐", "sale_price": 300}],
        }
        with patch("apps.bot8p.tools.goods._site_id", return_value="s1"):
            from apps.bot8p.tools.goods import goods_list
            result = await goods_list({"category_id": "c1"}, MagicMock())
            assert result["data"][0]["sale_price"] == "3.00元"

    @pytest.mark.asyncio
    async def test_site_id_injection(self, mock_auth_request):
        mock_auth_request.return_value = {"code": 200, "data": []}
        with patch("apps.bot8p.tools.goods._site_id", return_value="s1"):
            from apps.bot8p.tools.goods import goods_categories
            await goods_categories({}, MagicMock())
            params = mock_auth_request.call_args[1].get("params") or mock_auth_request.call_args[0][4]
            assert params["site_id"] == "s1"
