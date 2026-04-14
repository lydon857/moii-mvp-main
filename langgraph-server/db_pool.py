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

    # 在新库里确保 vector 扩展 + 记忆系统表存在
    try:
        db_conn = await asyncpg.connect(
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD,
            database=DB_NAME,
        )
        try:
            await db_conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            await _ensure_memory_tables(db_conn)
        finally:
            await db_conn.close()
    except Exception as e:
        logger.warning("ensure_database: 扩展/建表确认失败: %s", e)


async def _ensure_memory_tables(conn: asyncpg.Connection) -> None:
    """记忆系统三张表自动建表（幂等）"""
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS memory_facts (
            id             BIGSERIAL PRIMARY KEY,
            paper_id       VARCHAR(64)  NOT NULL,
            category       VARCHAR(32)  NOT NULL,
            key            VARCHAR(128) NOT NULL,
            value          TEXT         NOT NULL,
            value_type     VARCHAR(8)   NOT NULL DEFAULT 'string',
            confidence     REAL         NOT NULL DEFAULT 0.5,
            source         VARCHAR(16)  NOT NULL DEFAULT 'inferred',
            source_count   INT          NOT NULL DEFAULT 1,
            scope          VARCHAR(16)  NOT NULL DEFAULT 'local',
            sync_status    VARCHAR(16)  NOT NULL DEFAULT 'pending',
            sync_version   BIGINT       NOT NULL DEFAULT 0,
            origin_site_id VARCHAR(64),
            created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
            expired_at     TIMESTAMPTZ,
            UNIQUE(paper_id, category, key)
        )
    """)
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS memory_profiles (
            paper_id       VARCHAR(64) PRIMARY KEY,
            local_profile  TEXT,
            global_profile TEXT,
            generated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            fact_count     INT         NOT NULL DEFAULT 0,
            sync_version   BIGINT      NOT NULL DEFAULT 0
        )
    """)
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS memory_fact_log (
            id              BIGSERIAL PRIMARY KEY,
            paper_id        VARCHAR(64) NOT NULL,
            action          VARCHAR(16) NOT NULL,
            category        VARCHAR(32),
            key             VARCHAR(128),
            old_value       TEXT,
            new_value       TEXT,
            trigger         VARCHAR(32),
            conversation_id VARCHAR(64),
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)
    # 索引（IF NOT EXISTS 需要 PG 9.5+）
    for stmt in [
        "CREATE INDEX IF NOT EXISTS idx_facts_paper ON memory_facts(paper_id)",
        "CREATE INDEX IF NOT EXISTS idx_facts_sync ON memory_facts(sync_status) WHERE sync_status = 'pending'",
        "CREATE INDEX IF NOT EXISTS idx_facts_expire ON memory_facts(expired_at) WHERE expired_at IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_fact_log_paper ON memory_fact_log(paper_id, created_at DESC)",
    ]:
        await conn.execute(stmt)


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
