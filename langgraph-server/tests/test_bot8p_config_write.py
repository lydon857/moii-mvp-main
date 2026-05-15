"""bot8p.tools.config_write 单元测试 — 5 个 stub 函数全部抛 BusinessError。"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock

from apps.bot8p.tools.config_write import (
    set_goods_price,
    set_goods_status,
    set_member_level_threshold,
    set_billing_period,
    set_area_rate,
)
from engine.tool_registry import BusinessError


_STUB_FUNCTIONS = [
    (set_goods_price, "config.set_goods_price"),
    (set_goods_status, "config.set_goods_status"),
    (set_member_level_threshold, "config.set_member_level_threshold"),
    (set_billing_period, "config.set_billing_period"),
    (set_area_rate, "config.set_area_rate"),
]


@pytest.mark.parametrize("func,tool_name", _STUB_FUNCTIONS)
async def test_stub_raises_business_error(func, tool_name):
    with pytest.raises(BusinessError, match="暂未开放"):
        await func({}, AsyncMock())
