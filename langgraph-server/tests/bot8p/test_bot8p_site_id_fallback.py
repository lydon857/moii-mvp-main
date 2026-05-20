"""bot8p manager.* 工具在 UPSTREAM_AUTH_USERNAME 未配置时的兜底行为。

需求来源：site_id 是部署级唯一可信源，未配置就调用上游 = 数据错位风险。
所有 manager.* 工具必须**抛 BusinessError**，**不能**返回空响应或瞎填默认 site。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from engine.tool_registry import BusinessError


# ── 全部 6 个 manager.* 工具 ────────────────────────────────────────


def _all_manager_tools():
    """返回 (工具名, 协程函数, 默认参数) 三元组列表。"""
    from apps.bot8p.tools.manager import (
        manager_health,
        shift_summary,
        store_overview,
        revenue_stats,
        member_levels,
        recharge_ranking,
    )
    return [
        ("manager.health", manager_health, {}),
        ("manager.shift", shift_summary, {}),
        ("manager.overview", store_overview, {}),
        ("manager.revenue", revenue_stats, {"range_type": "today"}),
        ("manager.member_levels", member_levels, {"range_type": "month"}),
        ("manager.recharge_rank", recharge_ranking, {"limit": 10}),
    ]


@pytest.mark.parametrize(
    "username_value",
    ["", "   ", None],
    ids=["empty", "whitespace", "none"],
)
@pytest.mark.parametrize(
    "tool_name,tool_func,args",
    _all_manager_tools(),
    ids=[t[0] for t in _all_manager_tools()],
)
async def test_manager_raises_business_error_when_site_id_missing(
    tool_name, tool_func, args, username_value, mock_auth_request,
):
    """site_id 缺失时，每个 manager.* 工具都必须抛 BusinessError，且不调上游。"""
    mock_auth_request.return_value = {"code": 200, "data": {}}

    with patch(
        "apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", username_value,
    ):
        with pytest.raises(BusinessError) as exc_info:
            await tool_func(args, MagicMock())

    # 错误信息必须明确指出问题（不是瞎兜底为空响应）
    assert "UPSTREAM_AUTH_USERNAME" in str(exc_info.value) or "site_id" in str(
        exc_info.value
    )
    # 关键：上游一次都没被调（防御「半调用 + 空响应」的兜底）
    assert mock_auth_request.call_count == 0, (
        f"{tool_name} 在 site_id 缺失时仍调用了 auth_request，"
        f"call_count={mock_auth_request.call_count}"
    )


async def test_manager_returns_data_when_site_id_present(mock_auth_request):
    """正向对照：有效 site_id 下，工具应正常调用上游并返回。"""
    mock_auth_request.return_value = {"code": 200, "data": {"ok": True}}

    with patch("apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", "site-001"):
        from apps.bot8p.tools.manager import manager_health
        result = await manager_health({}, MagicMock())

    assert result["code"] == 200
    assert mock_auth_request.call_count == 1


async def test_business_error_carries_tool_name():
    """BusinessError 必须带 tool_name='bot8p'，给 audit/UI 兜底文案用。"""
    from apps.bot8p.tools.manager import shift_summary

    with patch("apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", ""):
        with pytest.raises(BusinessError) as exc_info:
            await shift_summary({}, MagicMock())

    err = exc_info.value
    assert getattr(err, "tool_name", None) == "bot8p"
