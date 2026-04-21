"""共享数据库工具 — DB 配置 + ensure_database + 连接池生命周期。

这里只放**通用** DB 能力；app 专属的 schema/DDL 放在 `apps/<name>/schema.py`
或 `apps/<name>/models.py`，由 app lifespan 自己调。
"""
from __future__ import annotations

import logging
import os

import asyncpg

logger = logging.getLogger(__name__)

# ── 配置（所有 DB 类 app 共用） ────────────────────────────
DB_HOST = os.getenv("DB_HOST", "db_postgres")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "dify")


async def ensure_database(db_name: str | None = None) -> None:
    """升级兜底：旧站点已有数据卷会绕过 postgres-init，启动时自动建库。

    多个 app 同时启动时会并发跑这段逻辑，CREATE DATABASE 没有 IF NOT EXISTS，
    捕获 DuplicateDatabaseError 让后启动的容器幂等。
    """
    target = db_name or DB_NAME
    try:
        sys_conn = await asyncpg.connect(
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD, database="postgres",
        )
    except Exception as e:
        logger.warning("ensure_database: 连接 postgres 系统库失败，跳过: %s", e)
        return
    try:
        exists = await sys_conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", target
        )
        if exists:
            return
        try:
            await sys_conn.execute(f'CREATE DATABASE "{target}"')
            logger.warning("ensure_database: 已自动创建数据库 %s", target)
        except (asyncpg.DuplicateDatabaseError, asyncpg.UniqueViolationError):
            logger.info("ensure_database: %s 已被并发创建", target)
    finally:
        await sys_conn.close()


async def create_pool(
    db_name: str | None = None,
    min_size: int = 2,
    max_size: int = 10,
) -> asyncpg.Pool:
    """创建连接池，使用共享 DB 配置。"""
    return await asyncpg.create_pool(
        host=DB_HOST, port=DB_PORT,
        user=DB_USER, password=DB_PASSWORD,
        database=db_name or DB_NAME,
        min_size=min_size, max_size=max_size,
    )
