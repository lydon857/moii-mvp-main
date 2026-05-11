"""moii 库表结构 — 与 postgres-init/02-create-moii-tables.sql 保持一致。

旧站点 PGDATA 已存在会绕过 postgres-init/，memory app 在启动时兜底建表。
所有 CREATE TABLE IF NOT EXISTS 都是幂等的，可重复执行。
"""
from __future__ import annotations

import asyncpg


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
    """在已连到目标库的连接上跑建表。对旧数据卷兜底。"""
    await conn.execute(MOII_SCHEMA_SQL)
    has_col = await conn.fetchval(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name='user_sessions' AND column_name='machine_id'"
    )
    if not has_col:
        await conn.execute(
            "ALTER TABLE user_sessions ADD COLUMN machine_id TEXT DEFAULT ''"
        )
