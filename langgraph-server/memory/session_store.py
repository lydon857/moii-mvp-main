"""
会话状态持久化 — 解决每轮 Dify 调用 LangGraph state 全新的问题
用 conversation_id 做 key，在 pclaw 库存跨轮次状态字段
"""

from __future__ import annotations

import logging
import os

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
    clarify_pending BOOLEAN DEFAULT FALSE,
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
    -- [J6] 老库 backwards compat：加 clarify_pending 列
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_name='langgraph_sessions' AND column_name='clarify_pending') THEN
        ALTER TABLE langgraph_sessions ADD COLUMN clarify_pending BOOLEAN DEFAULT FALSE;
    END IF;
END $$;
"""

# 需要持久化的字段 —— [F9] 按 app 切（task:MOII-357）
# 共有：machine_id/user_name/site_id/session_id/last_intent
# moii-only：paper_id（研报）/ user_memory（研报个性化）
# bot8p-only：last_clarify_query（5-vip clarify 多轮）
_SHARED_PERSIST = ["machine_id", "user_name", "site_id", "session_id", "last_intent"]
PERSIST_FIELDS = {
    "moii":  ["paper_id", "user_memory", *_SHARED_PERSIST],
    "bot8p": ["last_clarify_query", "clarify_pending", *_SHARED_PERSIST],
}

# 除共有字段外不得跨 app 重叠（防 user_memory 漏进 bot8p / clarify 漏进 moii）
assert (set(PERSIST_FIELDS["moii"]) - set(_SHARED_PERSIST)).isdisjoint(
    set(PERSIST_FIELDS["bot8p"]) - set(_SHARED_PERSIST)
), "PERSIST_FIELDS 跨 app 字段污染（除共有字段外不得重叠）"


def _current_app() -> str:
    return os.getenv("APP", "moii") or "moii"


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
                   site_id, session_id, user_memory, last_intent, last_clarify_query,
                   clarify_pending
            FROM langgraph_sessions
            WHERE conversation_id = $1
              AND updated_at > NOW() - make_interval(hours => $2)
        """, conversation_id, SESSION_TTL_HOURS)
    if not row:
        return None
    # [F9] 双向隔离：load 输出也按当前 app 的 PERSIST_FIELDS 过滤（save 已按 app 切，
    # 但 load 此前一次性读回所有列 → 共库/共表时同一 conversation_id 可能读回另一 app
    # 的字段。这里收口，保证隔离是双向的）。未知 APP 回落 moii 字段集。
    app = _current_app()
    allowed = set(PERSIST_FIELDS.get(app, PERSIST_FIELDS["moii"]))
    return {
        k: v for k, v in dict(row).items()
        if k in allowed and v is not None and v != ""
    }


async def save_session(conversation_id: str, state: dict):
    """保存本轮状态，upsert 语义"""
    if not conversation_id:
        return
    await _ensure_table()
    pool = await get_pool()
    # 只取当前 app 需要持久化的字段（F9 dict by app）
    app = _current_app()
    if app not in PERSIST_FIELDS:
        logger.warning("未知 APP=%r，回落 moii 持久化字段集（F9）", app)
    app_fields = PERSIST_FIELDS.get(app, PERSIST_FIELDS["moii"])
    fields = {}
    for k in app_fields:
        v = state.get(k)
        if v is not None:
            fields[k] = v
    if not fields:
        return

    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO langgraph_sessions (conversation_id, paper_id, machine_id,
                user_name, site_id, session_id, user_memory, last_intent, last_clarify_query,
                clarify_pending)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
            ON CONFLICT (conversation_id) DO UPDATE SET
                paper_id = COALESCE(NULLIF(EXCLUDED.paper_id, ''), langgraph_sessions.paper_id),
                machine_id = COALESCE(NULLIF(EXCLUDED.machine_id, ''), langgraph_sessions.machine_id),
                user_name = COALESCE(NULLIF(EXCLUDED.user_name, ''), langgraph_sessions.user_name),
                site_id = COALESCE(NULLIF(EXCLUDED.site_id, ''), langgraph_sessions.site_id),
                session_id = COALESCE(EXCLUDED.session_id, langgraph_sessions.session_id),
                user_memory = COALESCE(NULLIF(EXCLUDED.user_memory, ''), langgraph_sessions.user_memory),
                last_intent = COALESCE(NULLIF(EXCLUDED.last_intent, ''), langgraph_sessions.last_intent),
                last_clarify_query = COALESCE(NULLIF(EXCLUDED.last_clarify_query, ''), langgraph_sessions.last_clarify_query),
                clarify_pending = EXCLUDED.clarify_pending,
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
            fields.get("clarify_pending", False),
        )
