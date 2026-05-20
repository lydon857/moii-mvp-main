"""集成测试 fixtures — 连接真实 PostgreSQL 和 Redis 容器。

环境变量由 docker-compose.test.yml 注入：
  DB_HOST=test-postgres  DB_PORT=5432  DB_USER=test  DB_PASSWORD=test  DB_NAME=moii_test
  REDIS_HOST=test-redis  REDIS_PORT=6379  REDIS_INTENT_DB=2
"""

from __future__ import annotations

import pytest


# ── 全局单例重置 ──


@pytest.fixture(autouse=True)
async def _reset_db_pool():
    """每个测试前重置 asyncpg 连接池，确保干净状态。"""
    import core.db_pool

    core.db_pool._pool = None
    yield
    if core.db_pool._pool and not core.db_pool._pool._closed:
        await core.db_pool._pool.close()
    core.db_pool._pool = None


@pytest.fixture(autouse=True)
async def _reset_redis():
    """每个测试前/后重置 Redis 单例并清理 intent_cache keys。"""
    import core.redis_client
    import engine.intent_cache as ic

    # setup：直接清引用，不 await close_redis()。pytest-asyncio function-scoped
    # 每个测试是新 event loop —— 上一轮残留的 _pool 内部 writer 绑在已关闭的旧
    # loop 上，跨 loop aclose() 会触发 "RuntimeError: Event loop is closed"。
    # 丢引用让 GC 收回；asyncpg / redis 连接析构是 best-effort，无副作用。
    core.redis_client._pool = None
    yield
    # teardown 在当前测试的 loop 内执行，可以安全使用 redis 单例做清理后再关。
    try:
        r = await core.redis_client.get_redis()
        await r.delete(ic._REDIS_KW_KEY, ic._REDIS_TS_KEY)
    except Exception:
        pass
    try:
        await core.redis_client.close_redis()
    except RuntimeError:
        # 防御：pool 已被外部清掉 / loop 已关
        core.redis_client._pool = None


@pytest.fixture(autouse=True)
def _reset_auth_token():
    """每个测试前重置 auth token 缓存。"""
    import apps.bot8p.tools.auth as auth_mod

    auth_mod._token = None
    auth_mod._token_expires_at = 0.0
    yield
    auth_mod._token = None
    auth_mod._token_expires_at = 0.0


@pytest.fixture(autouse=True)
def _reset_intent_cache():
    """每个测试前重置 intent_cache 内存状态。"""
    import engine.intent_cache as ic

    ic._mem_cache.clear()
    ic._mem_ts.clear()
    ic._loaded = False
    yield
    ic._mem_cache.clear()
    ic._mem_ts.clear()
    ic._loaded = False


@pytest.fixture(autouse=True)
def _reset_tool_registry_cache():
    """每个测试前清理工具结果缓存。"""
    import engine.tool_registry as tr

    tr._tool_cache.clear()
    tr._cache_tool_index.clear()
    yield
    tr._tool_cache.clear()
    tr._cache_tool_index.clear()


@pytest.fixture(autouse=True)
async def _reset_audit_log():
    """每个测试后清空 bot8p_audit_log 表，防止数据泄漏。"""
    yield
    try:
        from core.db_pool import get_pool
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM bot8p_audit_log")
    except Exception:
        pass


# ── 数据库辅助 ──


@pytest.fixture
async def db_pool():
    """获取真实 asyncpg 连接池。"""
    from core.db_pool import get_pool

    pool = await get_pool()
    return pool


@pytest.fixture
async def db_conn(db_pool):
    """获取单个数据库连接，测试结束后释放。"""
    async with db_pool.acquire() as conn:
        yield conn


# ── Redis 辅助 ──


@pytest.fixture
async def redis_client():
    """获取真实 Redis 客户端。"""
    from core.redis_client import get_redis

    r = await get_redis()
    return r
