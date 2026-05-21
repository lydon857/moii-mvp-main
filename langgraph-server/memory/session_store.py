"""
会话状态持久化 — 解决每轮 Dify 调用 LangGraph state 全新的问题
用 conversation_id 做 key，在 pclaw 库存跨轮次状态字段
"""

from __future__ import annotations

import logging

from core.config import SESSION_TTL_HOURS
from core.db_pool import get_pool, close_pool  # noqa: F401 — close_pool 供外部 import

logger = logging.getLogger(__name__)

_DDL = """
CREATE TABLE IF NOT EXISTS langgraph_sessions (
    conversation_id TEXT PRIMARY KEY,
    paper_id        TEXT DEFAULT '',
    machine_id      TEXT DEFAULT '',
    user_name       TEXT DEFAULT '',
    site_id         TEXT DEFAULT '',
    session_id      INTEGER,
    user_memory     TEXT DEFAULT '',
    last_intent     TEXT DEFAULT '',
    last_clarify_query TEXT DEFAULT '',  -- [J1 / 5-vip §B] F6 cleanup（task:MOII-356）
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ls_updated ON langgraph_sessions(updated_at);
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_name='langgraph_sessions' AND column_name='card_id') THEN
        ALTER TABLE langgraph_sessions RENAME COLUMN card_id TO paper_id;
    END IF;
    -- [J1] 老数据库 backwards compat：加 last_clarify_query 列
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name='langgraph_sessions' AND column_name='last_clarify_query') THEN
        ALTER TABLE langgraph_sessions ADD COLUMN last_clarify_query TEXT DEFAULT '';
    END IF;
END $$;
"""

# 需要持久化的字段
PERSIST_FIELDS = [
    "paper_id", "machine_id", "user_name",
    "site_id", "session_id", "user_memory", "last_intent",
    "last_clarify_query",  # [J1 / 5-vip §B] task:MOII-356
]


_ddl_done = False


async def _ensure_table():
    """首次调用时执行 DDL（幂等）"""
    global _ddl_done
    if _ddl_done:
        return
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(_DDL)
    _ddl_done = True
    logger.info("langgraph_sessions 表已就绪")


async def load_session(conversation_id: str) -> dict | None:
    """加载上一轮的持久化状态，TTL 过期返回 None"""
    if not conversation_id:
        return None
    await _ensure_table()
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT paper_id, machine_id, user_name,
                   site_id, session_id, user_memory, last_intent, last_clarify_query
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
    await _ensure_table()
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
            INSERT INTO langgraph_sessions (conversation_id, paper_id, machine_id,
                user_name, site_id, session_id, user_memory, last_intent, last_clarify_query)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            ON CONFLICT (conversation_id) DO UPDATE SET
                paper_id = COALESCE(NULLIF(EXCLUDED.paper_id, ''), langgraph_sessions.paper_id),
                machine_id = COALESCE(NULLIF(EXCLUDED.machine_id, ''), langgraph_sessions.machine_id),
                user_name = COALESCE(NULLIF(EXCLUDED.user_name, ''), langgraph_sessions.user_name),
                site_id = COALESCE(NULLIF(EXCLUDED.site_id, ''), langgraph_sessions.site_id),
                session_id = COALESCE(EXCLUDED.session_id, langgraph_sessions.session_id),
                user_memory = COALESCE(NULLIF(EXCLUDED.user_memory, ''), langgraph_sessions.user_memory),
                last_intent = COALESCE(NULLIF(EXCLUDED.last_intent, ''), langgraph_sessions.last_intent),
                last_clarify_query = COALESCE(NULLIF(EXCLUDED.last_clarify_query, ''), langgraph_sessions.last_clarify_query),
                updated_at = NOW()
        """,
            conversation_id,
            fields.get("paper_id", ""),
            fields.get("machine_id", ""),
            fields.get("user_name", ""),
            fields.get("site_id", ""),
            fields.get("session_id"),
            fields.get("user_memory", ""),
            fields.get("last_intent", ""),
            fields.get("last_clarify_query", ""),
        )
