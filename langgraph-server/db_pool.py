"""
共享 asyncpg 连接池 — moii 数据库
session_store 和 conversation_store 共享一个连接池以减少数据库连接数。
"""

from __future__ import annotations

import asyncio
import logging
import os

import asyncpg

from config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD

logger = logging.getLogger(__name__)

DB_NAME = os.getenv("DB_NAME", "moii")

_pool: asyncpg.Pool | None = None
_pool_lock = asyncio.Lock()


async def _ensure_database() -> None:
    """升级场景兜底:已有 dify 数据卷但缺 moii 库时,自动创建。
    postgres-init/*.sql 仅在 PGDATA 全新初始化时执行,旧站点升级会绕过它。
    """
    try:
        sys_conn = await asyncpg.connect(
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD,
            database="postgres",
        )
    except Exception as e:
        logger.warning("ensure_database: 无法连接 postgres 系统库,跳过自检: %s", e)
        return
    try:
        exists = await sys_conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", DB_NAME
        )
        if not exists:
            await sys_conn.execute(f'CREATE DATABASE "{DB_NAME}"')
            logger.warning("ensure_database: 已自动创建数据库 %s", DB_NAME)
    finally:
        await sys_conn.close()

    # 在新库里确保 vector 扩展存在
    try:
        db_conn = await asyncpg.connect(
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD,
            database=DB_NAME,
        )
        try:
            await db_conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        finally:
            await db_conn.close()
    except Exception as e:
        logger.warning("ensure_database: vector 扩展确认失败: %s", e)


async def get_pool() -> asyncpg.Pool:
    """获取或创建共享连接池（双重检查锁）"""
    global _pool
    if _pool is None or _pool._closed:
        async with _pool_lock:
            if _pool is None or _pool._closed:
                await _ensure_database()
                _pool = await asyncpg.create_pool(
                    host=DB_HOST, port=DB_PORT,
                    user=DB_USER, password=DB_PASSWORD,
                    database=DB_NAME, min_size=2, max_size=10,
                )
                logger.info("共享 %s 连接池已创建", DB_NAME)
    return _pool


async def close_pool():
    """关闭共享连接池"""
    global _pool
    if _pool and not _pool._closed:
        await _pool.close()
        _pool = None
        logger.info("共享连接池已关闭")
