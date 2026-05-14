"""场景 6：fast_path 全链路集成测试。

验证：
- 关键词命中 → 工具执行 → 返回结果
- 纠正语气跳过 fast_path
- 工具失败时降级到 LLM
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest


async def test_fast_path_keyword_hit():
    """关键词命中 → execute_tool → FastPathHit。"""
    from apps.bot8p.fast_path import try_fast_path

    mock_result = {
        "success": True,
        "data": {
            "settlement_summary": {
                "current_shift_revenue_amount_yuan": "500.00",
                "previous_shift_carryover_amount_yuan": "100.00",
                "current_shift_carryover_amount_yuan": "200.00",
                "submitted_cash_amount_yuan": "300.00",
            },
            "channel_summary": {
                "cash_amount_yuan": "200.00",
                "online_amount_yuan": "150.00",
                "third_party_channel_amount_yuan": "100.00",
                "member_account_amount_yuan": "50.00",
            },
            "current_shifts": [{"operator": "张三"}],
        },
    }

    with (
        patch("apps.bot8p.fast_path.execute_tool", new_callable=AsyncMock, return_value=mock_result),
        patch("apps.bot8p.fast_path.list_skills", return_value=["shift_report"]),
        patch("apps.bot8p.fast_path.load_fast_paths", return_value=[
            {"keywords": ["交班"], "tool": "manager.shift", "args": {}}
        ]),
    ):
        hit = await try_fast_path("交班")

    assert hit is not None
    assert hit.intent == "shift_report"
    assert hit.tool_name == "manager.shift"
    assert "500" in hit.reply


async def test_fast_path_correction_skip():
    """纠正语气关键词 → 跳过 fast_path，返回 None。"""
    from apps.bot8p.fast_path import try_fast_path

    result = await try_fast_path("不是交班，我要看今天的营收数据")
    assert result is None


async def test_fast_path_tool_failure_fallback():
    """工具失败时 fast_path 不命中，交给 LLM 兜底。"""
    from apps.bot8p.fast_path import try_fast_path

    mock_result = {"success": False, "error": "上游不可用"}

    with (
        patch("apps.bot8p.fast_path.execute_tool", new_callable=AsyncMock, return_value=mock_result),
        patch("apps.bot8p.fast_path.list_skills", return_value=["shift_report"]),
        patch("apps.bot8p.fast_path.load_fast_paths", return_value=[
            {"keywords": ["交班"], "tool": "manager.shift", "args": {}}
        ]),
    ):
        hit = await try_fast_path("交班")

    assert hit is None
