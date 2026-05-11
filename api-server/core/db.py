"""共享数据库工具 — DB 连接配置 + lifespan 骨架。

这里只放**通用** DB 能力；app 专属的 schema/DDL 放在 `apps/<name>/ddl.py`
或 `apps/<name>/models.py`，由 `setup_db(ensure_schema=...)` 注入。

各 app 必须在自己的 main.py 声明 `DB_NAME = os.getenv("DB_NAME", "<app 默认库>")`，
不再依赖本模块的 module-level 默认值（避免漏配时所有 app 都走 "dify" 而 memory 走 "moii"）。
"""
from __future__ import annotations

import logging
import os
from collections.abc import Awaitable, Callable

import asyncpg
from fastapi import FastAPI

logger = logging.getLogger(__name__)

DB_HOST = os.getenv("DB_HOST", "db_postgres")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")


async def ensure_database(db_name: str) -> None:
    """升级兜底：旧站点已有数据卷会绕过 postgres-init，启动时自动建库。

    多个 app 同时启动时会并发跑这段逻辑，CREATE DATABASE 没有 IF NOT EXISTS，
    捕获 DuplicateDatabaseError 让后启动的容器幂等。
    """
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
            "SELECT 1 FROM pg_database WHERE datname = $1", db_name
        )
        if exists:
            return
        try:
            await sys_conn.execute(f'CREATE DATABASE "{db_name}"')
            logger.warning("ensure_database: 已自动创建数据库 %s", db_name)
        except (asyncpg.DuplicateDatabaseError, asyncpg.UniqueViolationError):
            logger.info("ensure_database: %s 已被并发创建", db_name)
    finally:
        await sys_conn.close()


async def create_pool(
    db_name: str,
    min_size: int = 2,
    max_size: int = 10,
) -> asyncpg.Pool:
    """创建连接池，使用共享 DB 配置。db_name 必填。"""
    return await asyncpg.create_pool(
        host=DB_HOST, port=DB_PORT,
        user=DB_USER, password=DB_PASSWORD,
        database=db_name,
        min_size=min_size, max_size=max_size,
    )


ConnCallback = Callable[[asyncpg.Connection], Awaitable[None]]


async def setup_db(
    app: FastAPI,
    *,
    db_name: str,
    ensure_schema: ConnCallback | None = None,
    seed: ConnCallback | None = None,
) -> None:
    """lifespan startup helper: ensure_database + create_pool + ensure_schema + seed。

    三个 app（menu / maintenance / memory）启动序列完全一致，抽到这里。
    pool 挂到 `app.state.pool`，handler 通过 `Depends(get_pool)` 取。
    """
    await ensure_database(db_name)
    app.state.pool = await create_pool(db_name=db_name)
    async with app.state.pool.acquire() as conn:
        if ensure_schema:
            await ensure_schema(conn)
        if seed:
            await seed(conn)


async def teardown_db(app: FastAPI) -> None:
    """lifespan shutdown helper: 关闭 pool（如已创建）。"""
    pool = getattr(app.state, "pool", None)
    if pool is not None:
        await pool.close()
