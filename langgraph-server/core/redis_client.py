"""
Async Redis 单例 — 供 intent_cache 等模块使用
使用 DB2，与 Dify(DB0) / Celery(DB1) 隔离
"""

from __future__ import annotations

import logging

import redis.asyncio as aioredis

from core.config import REDIS_HOST, REDIS_INTENT_DB, REDIS_PASSWORD, REDIS_PORT

_logger = logging.getLogger(__name__)

_pool: aioredis.Redis | None = None


async def get_redis() -> aioredis.Redis:
    """获取 async Redis 连接（懒初始化，全局复用）"""
    global _pool
    if _pool is None:
        _pool = aioredis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            password=REDIS_PASSWORD or None,
            db=REDIS_INTENT_DB,
            decode_responses=True,
            socket_connect_timeout=3,
            retry_on_timeout=True,
        )
        _logger.info("Redis 连接已建立: %s:%s db=%s", REDIS_HOST, REDIS_PORT, REDIS_INTENT_DB)
    return _pool


async def close_redis() -> None:
    """关闭连接池（graceful shutdown 时调用）"""
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None
        _logger.info("Redis 连接已关闭")
