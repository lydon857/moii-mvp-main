"""bot8p.tools.utils 单元测试。"""

from __future__ import annotations

import pytest
from unittest.mock import patch

from apps.bot8p.tools.utils import fen_to_yuan, site_id
from engine.tool_registry import BusinessError


# ── site_id() ────────────────────────────────────────────────


class TestSiteId:
    def test_returns_configured_value(self):
        with patch("apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", "site-001"):
            assert site_id() == "site-001"

    def test_strips_whitespace(self):
        with patch("apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", "  site-002  "):
            assert site_id() == "site-002"

    def test_raises_on_empty_string(self):
        with patch("apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", ""):
            with pytest.raises(BusinessError):
                site_id()

    def test_raises_on_none(self):
        with patch("apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", None):
            with pytest.raises(BusinessError):
                site_id()

    def test_raises_on_whitespace_only(self):
        with patch("apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", "   "):
            with pytest.raises(BusinessError):
                site_id()


# ── fen_to_yuan() ────────────────────────────────────────────


class TestFenToYuan:
    def test_normal(self):
        assert fen_to_yuan(500) == "5.00元"

    def test_zero(self):
        assert fen_to_yuan(0) == "0.00元"

    def test_large_number(self):
        assert fen_to_yuan(99999) == "999.99元"

    def test_negative(self):
        assert fen_to_yuan(-100) == "-1.00元"

    def test_none_returns_str(self):
        assert fen_to_yuan(None) == "None"

    def test_string_number(self):
        assert fen_to_yuan("500") == "5.00元"

    def test_non_numeric_string(self):
        assert fen_to_yuan("abc") == "abc"

    def test_float_input(self):
        assert fen_to_yuan(123.0) == "1.23元"

    def test_rounding_half_up(self):
        """150 分应为 1.50 元（非截断）。杀死变异 int() 截断 vs round()。"""
        assert fen_to_yuan(150) == "1.50元"

    def test_rounding_155(self):
        """155 分应为 1.55 元。"""
        assert fen_to_yuan(155) == "1.55元"
