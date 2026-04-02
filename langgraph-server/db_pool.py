"""
共享 asyncpg 连接池 — pclaw 数据库
session_store 和 conversation_store 均连同一个 pclaw 库，
共享一个连接池以减少数据库连接数。
"""

from __future__ import annotations

import asyncio
import logging

import asyncpg

from config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD

logger = logging.getLogger(__name__)

DB_NAME = "pclaw"

_pool: asyncpg.Pool | None = None
_pool_lock = asyncio.Lock()


async def get_pool() -> asyncpg.Pool:
    """获取或创建 pclaw 数据库的共享连接池（双重检查锁）"""
    global _pool
    if _pool is None or _pool._closed:
        async with _pool_lock:
            if _pool is None or _pool._closed:
                _pool = await asyncpg.create_pool(
                    host=DB_HOST, port=DB_PORT,
                    user=DB_USER, password=DB_PASSWORD,
                    database=DB_NAME, min_size=2, max_size=10,
                )
                logger.info("共享 pclaw 连接池已创建")
    return _pool


async def close_pool():
    """关闭共享连接池"""
    global _pool
    if _pool and not _pool._closed:
        await _pool.close()
        _pool = None
        logger.info("共享 pclaw 连接池已关闭")
