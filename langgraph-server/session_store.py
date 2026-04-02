"""
会话状态持久化 — 解决每轮 Dify 调用 LangGraph state 全新的问题
用 conversation_id 做 key，在 pclaw 库存跨轮次状态字段
"""

from __future__ import annotations

import asyncio
import logging

import asyncpg

from config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, SESSION_TTL_HOURS

logger = logging.getLogger(__name__)

DB_NAME = "pclaw"

_pool: asyncpg.Pool | None = None

_DDL = """
CREATE TABLE IF NOT EXISTS langgraph_sessions (
    conversation_id TEXT PRIMARY KEY,
    card_id         TEXT DEFAULT '',
    machine_id      TEXT DEFAULT '',
    user_id         TEXT DEFAULT '',
    user_name       TEXT DEFAULT '',
    site_id         TEXT DEFAULT '',
    session_id      INTEGER,
    user_memory     TEXT DEFAULT '',
    last_intent     TEXT DEFAULT '',
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ls_updated ON langgraph_sessions(updated_at);
"""

# 需要持久化的字段
PERSIST_FIELDS = [
    "card_id", "machine_id", "user_id", "user_name",
    "site_id", "session_id", "user_memory", "last_intent",
]


_pool_lock = asyncio.Lock()


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None or _pool._closed:
        async with _pool_lock:
            if _pool is None or _pool._closed:
                _pool = await asyncpg.create_pool(
                    host=DB_HOST, port=DB_PORT,
                    user=DB_USER, password=DB_PASSWORD,
                    database=DB_NAME, min_size=2, max_size=10,
                )
                async with _pool.acquire() as conn:
                    await conn.execute(_DDL)
                logger.info("langgraph_sessions 表已就绪")
    return _pool


async def close_pool():
    global _pool
    if _pool and not _pool._closed:
        await _pool.close()
        _pool = None


async def load_session(conversation_id: str) -> dict | None:
    """加载上一轮的持久化状态，TTL 过期返回 None"""
    if not conversation_id:
        return None
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT card_id, machine_id, user_id, user_name,
                   site_id, session_id, user_memory, last_intent
            FROM langgraph_sessions
            WHERE conversation_id = $1
              AND updated_at > NOW() - make_interval(hours => $2)
        """, conversation_id, SESSION_TTL_HOURS)
    if not row:
        return None
    return {k: v for k, v in dict(row).items() if v is not None and v != ""}


async def save_session(conversation_id: str, state: dict):
    """保存本轮状态，upsert 语义"""
    if not conversation_id:
        return
    pool = await get_pool()
    # 只取需要持久化的字段
    fields = {}
    for k in PERSIST_FIELDS:
        v = state.get(k)
        if v is not None:
            fields[k] = v
    if not fields:
        return

    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO langgraph_sessions (conversation_id, card_id, machine_id, user_id,
                user_name, site_id, session_id, user_memory, last_intent)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            ON CONFLICT (conversation_id) DO UPDATE SET
                card_id = COALESCE(NULLIF(EXCLUDED.card_id, ''), langgraph_sessions.card_id),
                machine_id = COALESCE(NULLIF(EXCLUDED.machine_id, ''), langgraph_sessions.machine_id),
                user_id = COALESCE(NULLIF(EXCLUDED.user_id, ''), langgraph_sessions.user_id),
                user_name = COALESCE(NULLIF(EXCLUDED.user_name, ''), langgraph_sessions.user_name),
                site_id = COALESCE(NULLIF(EXCLUDED.site_id, ''), langgraph_sessions.site_id),
                session_id = COALESCE(EXCLUDED.session_id, langgraph_sessions.session_id),
                user_memory = COALESCE(NULLIF(EXCLUDED.user_memory, ''), langgraph_sessions.user_memory),
                last_intent = COALESCE(NULLIF(EXCLUDED.last_intent, ''), langgraph_sessions.last_intent),
                updated_at = NOW()
        """,
            conversation_id,
            fields.get("card_id", ""),
            fields.get("machine_id", ""),
            fields.get("user_id", ""),
            fields.get("user_name", ""),
            fields.get("site_id", ""),
            fields.get("session_id"),
            fields.get("user_memory", ""),
            fields.get("last_intent", ""),
        )
