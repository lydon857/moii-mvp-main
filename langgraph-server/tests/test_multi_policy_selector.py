"""#424/#425 selector 基础单测：profile 驱动 + 缓存稳定。"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from engine.multi_policy.candidates import generate_candidates
from engine.multi_policy.selector import select_policy


@pytest.mark.asyncio
async def test_select_returns_valid_policy_no_paper_id():
    """无 paper_id → 不查缓存，直接按 weight 选 1。"""
    cands = generate_candidates("foo")
    chosen, hit = await select_policy("", "foo", cands)
    assert chosen in {c["policy_id"] for c in cands}
    assert hit is False


@pytest.mark.asyncio
async def test_select_cache_hit_used_only_when_weights_tied():
    """缓存命中合法 policy + 无 profile 信号（weights 接近平局）→ cache 稳定返回。
    这是 cold-start 同问题不漂移的关键。
    """
    cands = generate_candidates("foo")
    with patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        AsyncMock(return_value="warm"),
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        AsyncMock(return_value=True),
    ) as set_mock:
        chosen, hit = await select_policy("paper-1", "今天有啥推荐", cands, user_memory="")
    assert chosen == "warm"
    assert hit is True
    set_mock.assert_called_once()  # 即便命中也会写回缓存（refresh TTL）


@pytest.mark.asyncio
async def test_select_cache_hit_invalid_policy_falls_through_to_weights():
    """缓存里存的是非法 policy_id（schema 升级 / 模板裁剪后残留）→ 走重选路径。"""
    cands = generate_candidates("foo")
    with patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        AsyncMock(return_value="legacy_invalid_pid"),
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        AsyncMock(return_value=True),
    ) as set_mock:
        chosen, hit = await select_policy("paper-1", "foo", cands)
    assert chosen in {"professional", "warm", "concise"}
    assert hit is False
    set_mock.assert_called_once()


@pytest.mark.asyncio
async def test_select_writes_cache_on_first_miss():
    cands = generate_candidates("foo")
    set_mock = AsyncMock(return_value=True)
    with patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        AsyncMock(return_value=None),
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        set_mock,
    ):
        chosen, hit = await select_policy("paper-2", "新问题", cands)
    assert hit is False
    set_mock.assert_called_once()
    args = set_mock.call_args.args
    assert args[0] == "paper-2"
    assert args[2] == chosen


@pytest.mark.asyncio
async def test_select_empty_candidates_returns_professional_fallback():
    chosen, hit = await select_policy("paper-1", "foo", [])
    assert chosen == "professional"
    assert hit is False
