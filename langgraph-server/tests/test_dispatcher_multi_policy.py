"""#424 dispatcher 多策略集成测试：开关 / intent 过滤 / context 注入。"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from engine.nodes.dispatcher import _maybe_attach_policy


@pytest.mark.asyncio
async def test_disabled_returns_none():
    ctx = {"paper_id": "p1"}
    with patch("core.config.S1_MULTI_POLICY_ENABLED", False):
        out = await _maybe_attach_policy(ctx, "今天有啥推荐", "food")
    assert out is None


@pytest.mark.asyncio
async def test_enabled_skill_intent_attaches_policy_id():
    ctx = {"paper_id": "p1"}
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        AsyncMock(return_value=None),
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        AsyncMock(return_value=True),
    ):
        out = await _maybe_attach_policy(ctx, "今天有啥推荐", "food")
    assert out is not None
    assert out["policy_id"] in {"professional", "warm", "concise"}
    assert len(out["candidates"]) == 3


@pytest.mark.asyncio
async def test_enabled_non_skill_intent_skipped():
    """greeting/clarify/complaint 等系统回复 intent 不需要风格切换。"""
    ctx = {"paper_id": "p1"}
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True):
        for intent in ["greeting", "clarify", "complaint", "out_of_scope"]:
            out = await _maybe_attach_policy(ctx, "hi", intent)
            assert out is None, f"intent {intent} should be skipped"


@pytest.mark.asyncio
async def test_selector_exception_swallowed_returns_none():
    """selector 抛异常 → dispatcher 不挂，返回 None 走单策略兜底。"""
    ctx = {"paper_id": "p1"}
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), patch(
        "engine.multi_policy.selector.select_policy",
        AsyncMock(side_effect=RuntimeError("boom")),
    ):
        out = await _maybe_attach_policy(ctx, "msg", "food")
    assert out is None
