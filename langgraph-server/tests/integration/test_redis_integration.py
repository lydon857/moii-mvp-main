"""场景 2：Redis 真实交互集成测试。

验证：
- intent_cache load/learn 全链路（内存 + Redis 双写）
- TTL 过期清理
- Redis 连接失败时降级行为
"""

from __future__ import annotations

import time

import pytest


# ── 2.1 load/learn 全链路 ──


async def test_intent_cache_load_and_learn(redis_client):
    """手动写入 Redis → load_from_redis → 内存缓存正确；learn 双写。"""
    import engine.intent_cache as ic

    now = str(time.time())
    await redis_client.hset(ic._REDIS_KW_KEY, mapping={"交班": "shift_report", "营收": "revenue_query"})
    await redis_client.hset(ic._REDIS_TS_KEY, mapping={"交班": now, "营收": now})

    count = await ic.load_from_redis()
    assert count == 2
    assert ic._mem_cache["交班"] == "shift_report"
    assert ic._mem_cache["营收"] == "revenue_query"

    await ic.learn(["会员查询"], "member_query")
    assert ic._mem_cache["会员查询"] == "member_query"

    redis_val = await redis_client.hget(ic._REDIS_KW_KEY, "会员查询")
    assert redis_val == "member_query"


async def test_intent_cache_lookup(redis_client):
    """lookup 应按关键词长度降序匹配。"""
    import engine.intent_cache as ic

    ic._mem_cache["交班"] = "shift_report"
    ic._mem_cache["今天交班"] = "shift_report"

    assert ic.lookup("帮我今天交班") == "shift_report"
    assert ic.lookup("没有匹配") is None


# ── 2.2 TTL 过期清理 ──


async def test_intent_cache_ttl_expiry(redis_client):
    """31 天前的关键词应在 load_from_redis 时被清理。"""
    import engine.intent_cache as ic

    old_ts = str(time.time() - 31 * 86400)
    new_ts = str(time.time())

    await redis_client.hset(ic._REDIS_KW_KEY, mapping={"过期词": "old_intent", "新词": "new_intent"})
    await redis_client.hset(ic._REDIS_TS_KEY, mapping={"过期词": old_ts, "新词": new_ts})

    count = await ic.load_from_redis()
    assert count == 1
    assert "新词" in ic._mem_cache
    assert "过期词" not in ic._mem_cache

    redis_old = await redis_client.hget(ic._REDIS_KW_KEY, "过期词")
    assert redis_old is None


# ── 2.3 Redis 连接失败降级 ──


async def test_intent_cache_redis_down_graceful(monkeypatch):
    """Redis 不可用时 load_from_redis 返回 0，不抛异常。"""
    import engine.intent_cache as ic
    import core.redis_client

    monkeypatch.setenv("REDIS_HOST", "invalid-host-does-not-exist")
    monkeypatch.setenv("REDIS_PORT", "6379")
    core.redis_client._pool = None

    count = await ic.load_from_redis()
    assert count == 0
    assert ic._loaded is True


async def test_intent_cache_learn_redis_down(monkeypatch):
    """Redis 不可用时 learn 仍更新内存缓存，Redis 写失败被吞。"""
    import engine.intent_cache as ic
    import core.redis_client

    monkeypatch.setenv("REDIS_HOST", "invalid-host-does-not-exist")
    monkeypatch.setenv("REDIS_PORT", "6379")
    core.redis_client._pool = None

    await ic.learn(["测试词"], "test_intent")
    assert ic._mem_cache["测试词"] == "test_intent"
