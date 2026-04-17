"""共享数据库工具 — DB 配置 + ensure_database + 连接池生命周期"""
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
            # 并发：另一个容器抢先建好了
            logger.info("ensure_database: %s 已被并发创建", target)
    finally:
        await sys_conn.close()


# ── moii 库 schema（与 postgres-init/02-create-moii-tables.sql 保持一致）────
# 旧站点没跑过 postgres-init 时，由 memory app 在启动时兜底建表。
MOII_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) UNIQUE NOT NULL,
    user_name VARCHAR(64) DEFAULT '',
    phone VARCHAR(20) DEFAULT '',
    sex INT DEFAULT 0,
    account_level INT DEFAULT 0,
    total_visits INT DEFAULT 0,
    total_hours FLOAT DEFAULT 0,
    first_seen_at TIMESTAMP DEFAULT NOW(),
    last_seen_at TIMESTAMP DEFAULT NOW(),
    last_store_id VARCHAR(64) DEFAULT '',
    last_store_name VARCHAR(128) DEFAULT '',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_users_paper_id ON users(paper_id);

CREATE TABLE IF NOT EXISTS user_profiles (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL REFERENCES users(paper_id),
    favorite_games TEXT[] DEFAULT '{}',
    preferred_genres TEXT[] DEFAULT '{}',
    skill_level VARCHAR(16) DEFAULT '',
    favorite_food TEXT[] DEFAULT '{}',
    avg_spend_per_visit FLOAT DEFAULT 0,
    preferred_recharge INT DEFAULT 0,
    avg_group_size INT DEFAULT 1,
    preferred_zone VARCHAR(32) DEFAULT '',
    preferred_time VARCHAR(16) DEFAULT '',
    communication_style VARCHAR(16) DEFAULT 'normal',
    sync_version INT DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_profiles_paper_id ON user_profiles(paper_id);

CREATE TABLE IF NOT EXISTS user_sessions (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    store_id VARCHAR(64) DEFAULT '',
    store_name VARCHAR(128) DEFAULT '',
    machine_id TEXT DEFAULT '',
    conversation_id VARCHAR(64) DEFAULT '',
    started_at TIMESTAMP DEFAULT NOW(),
    ended_at TIMESTAMP,
    message_count INT DEFAULT 0,
    summary TEXT DEFAULT '',
    key_topics TEXT[] DEFAULT '{}',
    learned_preferences JSONB DEFAULT '{}',
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sessions_paper_id ON user_sessions(paper_id);
CREATE INDEX IF NOT EXISTS idx_sessions_conv ON user_sessions(conversation_id);

CREATE TABLE IF NOT EXISTS user_actions (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    store_id VARCHAR(64) DEFAULT '',
    session_id INT REFERENCES user_sessions(id),
    action_type VARCHAR(32) NOT NULL,
    content JSONB DEFAULT '{}',
    text_content TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_actions_paper ON user_actions(paper_id);
CREATE INDEX IF NOT EXISTS idx_actions_type ON user_actions(action_type);
CREATE INDEX IF NOT EXISTS idx_actions_time ON user_actions(created_at DESC);

CREATE TABLE IF NOT EXISTS conversation_messages (
    id SERIAL PRIMARY KEY,
    session_id INT REFERENCES user_sessions(id),
    paper_id VARCHAR(128) NOT NULL,
    role VARCHAR(16) NOT NULL,
    content TEXT NOT NULL,
    intent VARCHAR(32) DEFAULT '',
    tools_called TEXT[] DEFAULT '{}',
    metadata JSONB DEFAULT '{}',
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON conversation_messages(session_id);
CREATE INDEX IF NOT EXISTS idx_messages_paper ON conversation_messages(paper_id);

CREATE TABLE IF NOT EXISTS profile_learn_log (
    id SERIAL PRIMARY KEY,
    paper_id VARCHAR(128) NOT NULL,
    session_id INT REFERENCES user_sessions(id),
    field_name VARCHAR(64) NOT NULL,
    new_value TEXT NOT NULL,
    confidence FLOAT DEFAULT 0.5,
    created_at TIMESTAMP DEFAULT NOW()
);

ALTER TABLE user_profiles ADD COLUMN IF NOT EXISTS sync_version INT DEFAULT 0;

CREATE TABLE IF NOT EXISTS stores (
    store_id VARCHAR(64) PRIMARY KEY,
    store_name VARCHAR(128) NOT NULL,
    address TEXT DEFAULT '',
    wifi_name VARCHAR(64) DEFAULT '',
    business_hours VARCHAR(32) DEFAULT '24小时',
    fee_api_host VARCHAR(128) DEFAULT '',
    site_id VARCHAR(32) DEFAULT '',
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);
"""


async def ensure_moii_schema(conn: asyncpg.Connection) -> None:
    """在已连接到目标库的连接上跑建表脚本。CREATE TABLE IF NOT EXISTS 全幂等。"""
    await conn.execute(MOII_SCHEMA_SQL)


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
