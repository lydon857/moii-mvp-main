"""#424 multi_policy.cache 单测。Redis 用 fakeredis / mock 隔离。"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from engine.multi_policy import cache


@pytest.mark.asyncio
async def test_get_returns_none_for_empty_inputs():
    assert await cache.get_cached_policy("", "abc") is None
    assert await cache.get_cached_policy("paper-1", "") is None


@pytest.mark.asyncio
async def test_set_returns_false_for_empty_inputs():
    assert await cache.set_cached_policy("", "abc", "warm") is False
    assert await cache.set_cached_policy("paper-1", "", "warm") is False
    assert await cache.set_cached_policy("paper-1", "abc", "") is False


@pytest.mark.asyncio
async def test_set_then_get_roundtrip():
    fake = AsyncMock()
    fake.get.return_value = b"warm"
    fake.set = AsyncMock(return_value=True)
    with patch("engine.multi_policy.cache.get_redis", AsyncMock(return_value=fake)):
        ok = await cache.set_cached_policy("paper-1", "abc123", "warm")
        got = await cache.get_cached_policy("paper-1", "abc123")
    assert ok is True
    assert got == "warm"
    # 验证 TTL 24h 透传
    args, kwargs = fake.set.call_args
    assert kwargs.get("ex") == cache.POLICY_TTL_SECONDS


@pytest.mark.asyncio
async def test_get_handles_redis_exception_quietly():
    fake = AsyncMock()
    fake.get.side_effect = RuntimeError("redis down")
    with patch("engine.multi_policy.cache.get_redis", AsyncMock(return_value=fake)):
        out = await cache.get_cached_policy("paper-1", "abc")
    assert out is None  # 不抛，让上游走新选


@pytest.mark.asyncio
async def test_set_handles_redis_exception_quietly():
    fake = AsyncMock()
    fake.set.side_effect = RuntimeError("redis down")
    with patch("engine.multi_policy.cache.get_redis", AsyncMock(return_value=fake)):
        ok = await cache.set_cached_policy("paper-1", "abc", "warm")
    assert ok is False


@pytest.mark.asyncio
async def test_get_decodes_bytes():
    fake = AsyncMock()
    fake.get.return_value = b"professional"
    with patch("engine.multi_policy.cache.get_redis", AsyncMock(return_value=fake)):
        assert await cache.get_cached_policy("p", "h") == "professional"


@pytest.mark.asyncio
async def test_get_returns_none_when_key_missing():
    fake = AsyncMock()
    fake.get.return_value = None
    with patch("engine.multi_policy.cache.get_redis", AsyncMock(return_value=fake)):
        assert await cache.get_cached_policy("p", "h") is None
