"""memory (moii) DB 查询层 — 所有 SQL 集中这里。

Repository 方法只做单纯的 DB I/O，业务判断放 services.py。
"""
from __future__ import annotations

import json
from typing import Any

import asyncpg


# ── users / profile ──────────────────────────────────────
async def get_user(conn: asyncpg.Connection, paper_id: str) -> dict | None:
    row = await conn.fetchrow("SELECT * FROM users WHERE paper_id = $1", paper_id)
    return dict(row) if row else None


async def create_user(
    conn: asyncpg.Connection,
    *,
    paper_id: str,
    user_name: str,
    sex: int,
    account_level: int,
    site_id: str,
    store_name: str,
) -> None:
    await conn.execute(
        "INSERT INTO users (paper_id, user_name, sex, account_level, "
        "last_store_id, last_store_name, total_visits) "
        "VALUES ($1, $2, $3, $4, $5, $6, 1)",
        paper_id, user_name, sex, account_level, site_id, store_name,
    )
    await conn.execute(
        "INSERT INTO user_profiles (paper_id) VALUES ($1) ON CONFLICT DO NOTHING",
        paper_id,
    )


async def touch_last_seen(conn: asyncpg.Connection, paper_id: str) -> None:
    """同一人继续对话：只刷 last_seen_at，不增加访问次数。"""
    await conn.execute(
        "UPDATE users SET last_seen_at = NOW(), updated_at = NOW() WHERE paper_id = $1",
        paper_id,
    )


async def record_new_visit(
    conn: asyncpg.Connection,
    *,
    paper_id: str,
    site_id: str,
    store_name: str,
    user_name: str,
) -> dict | None:
    row = await conn.fetchrow(
        "UPDATE users SET "
        "last_seen_at = NOW(), last_store_id = $2, last_store_name = $3, "
        "total_visits = total_visits + 1, updated_at = NOW(), "
        "user_name = CASE WHEN $4 != '' THEN $4 ELSE user_name END "
        "WHERE paper_id = $1 RETURNING *",
        paper_id, site_id, store_name, user_name,
    )
    return dict(row) if row else None


async def get_profile(conn: asyncpg.Connection, paper_id: str) -> dict | None:
    row = await conn.fetchrow(
        "SELECT * FROM user_profiles WHERE paper_id = $1", paper_id
    )
    return dict(row) if row else None


async def get_profile_arrays(conn: asyncpg.Connection, paper_id: str) -> dict | None:
    """只取画像里两个数组字段，用于自动学习去重。"""
    row = await conn.fetchrow(
        "SELECT favorite_games, favorite_food FROM user_profiles WHERE paper_id = $1",
        paper_id,
    )
    return dict(row) if row else None


async def append_favorite_game(
    conn: asyncpg.Connection, paper_id: str, game: str
) -> None:
    await conn.execute(
        "UPDATE user_profiles SET "
        "favorite_games = array_append(array_remove(favorite_games, $2), $2), "
        "updated_at = NOW(), sync_version = sync_version + 1 "
        "WHERE paper_id = $1",
        paper_id, game,
    )


async def append_favorite_food(
    conn: asyncpg.Connection, paper_id: str, food: str
) -> None:
    await conn.execute(
        "UPDATE user_profiles SET "
        "favorite_food = array_append(array_remove(favorite_food, $2), $2), "
        "updated_at = NOW(), sync_version = sync_version + 1 "
        "WHERE paper_id = $1",
        paper_id, food,
    )


async def set_profile_field(
    conn: asyncpg.Connection, paper_id: str, field: str, value: Any
) -> None:
    """设置单个画像字段（白名单以外直接 raise）。仅供自动学习用。"""
    allowed = {"preferred_zone", "preferred_time", "avg_group_size"}
    if field not in allowed:
        raise ValueError(f"set_profile_field: 非白名单字段 {field!r}")
    await conn.execute(
        f"UPDATE user_profiles SET {field} = $2, updated_at = NOW(), "
        f"sync_version = sync_version + 1 WHERE paper_id = $1",
        paper_id, value,
    )


async def update_profile_fields(
    conn: asyncpg.Connection, paper_id: str, fields: dict[str, Any]
) -> int:
    """手动更新画像：按 fields 动态拼 SET 子句。返回更新字段数。"""
    if not fields:
        return 0
    updates = []
    params: list[Any] = [paper_id]
    idx = 2
    for field, value in fields.items():
        updates.append(f"{field} = ${idx}")
        params.append(value)
        idx += 1
    updates.append("updated_at = NOW()")
    updates.append("sync_version = sync_version + 1")
    await conn.execute(
        f"UPDATE user_profiles SET {', '.join(updates)} WHERE paper_id = $1",
        *params,
    )
    return len(fields)


# ── sessions ─────────────────────────────────────────────
async def find_active_session(
    conn: asyncpg.Connection, paper_id: str
) -> dict | None:
    row = await conn.fetchrow(
        "SELECT id FROM user_sessions "
        "WHERE paper_id = $1 AND ended_at IS NULL "
        "  AND created_at > NOW() - INTERVAL '10 minutes' "
        "ORDER BY created_at DESC LIMIT 1",
        paper_id,
    )
    return dict(row) if row else None


async def create_session(
    conn: asyncpg.Connection,
    *,
    paper_id: str,
    site_id: str,
    store_name: str,
    machine_id: str,
) -> int:
    return await conn.fetchval(
        "INSERT INTO user_sessions (paper_id, store_id, store_name, machine_id) "
        "VALUES ($1, $2, $3, $4) RETURNING id",
        paper_id, site_id, store_name, machine_id,
    )


async def latest_session_for_memory(
    conn: asyncpg.Connection, paper_id: str
) -> dict | None:
    row = await conn.fetchrow(
        "SELECT summary, key_topics FROM user_sessions "
        "WHERE paper_id = $1 ORDER BY created_at DESC LIMIT 1",
        paper_id,
    )
    return dict(row) if row else None


async def get_session(conn: asyncpg.Connection, session_id: int) -> dict | None:
    row = await conn.fetchrow(
        "SELECT paper_id, ended_at FROM user_sessions WHERE id = $1", session_id
    )
    return dict(row) if row else None


async def get_session_paper_id(
    conn: asyncpg.Connection, session_id: int
) -> str | None:
    return await conn.fetchval(
        "SELECT paper_id FROM user_sessions WHERE id = $1", session_id
    )


async def find_active_session_by_machine(
    conn: asyncpg.Connection, machine_id: str
) -> dict | None:
    row = await conn.fetchrow(
        "SELECT id, paper_id FROM user_sessions "
        "WHERE ended_at IS NULL AND message_count > 0 AND machine_id = $1 "
        "ORDER BY created_at DESC LIMIT 1",
        machine_id,
    )
    return dict(row) if row else None


async def list_recent_sessions(
    conn: asyncpg.Connection, paper_id: str, limit: int = 5
) -> list[dict]:
    rows = await conn.fetch(
        "SELECT id, store_name, summary, key_topics, created_at "
        "FROM user_sessions WHERE paper_id = $1 "
        "ORDER BY created_at DESC LIMIT $2",
        paper_id, limit,
    )
    return [dict(r) for r in rows]


async def close_session_with_summary(
    conn: asyncpg.Connection,
    *,
    session_id: int,
    summary: str,
    key_topics: list[str],
    learned: dict,
) -> None:
    await conn.execute(
        "UPDATE user_sessions SET "
        "ended_at = NOW(), summary = $2, key_topics = $3, learned_preferences = $4 "
        "WHERE id = $1",
        session_id, summary, key_topics, json.dumps(learned),
    )


async def close_empty_session(conn: asyncpg.Connection, session_id: int) -> None:
    await conn.execute(
        "UPDATE user_sessions SET ended_at = NOW() "
        "WHERE id = $1 AND ended_at IS NULL",
        session_id,
    )


async def find_idle_sessions(
    conn: asyncpg.Connection, idle_seconds: int, limit: int = 10
) -> list[dict]:
    rows = await conn.fetch(
        "SELECT s.id, s.paper_id FROM user_sessions s "
        "WHERE s.ended_at IS NULL AND s.message_count > 0 "
        "  AND s.created_at < NOW() - ($1 * INTERVAL '1 second') "
        "  AND NOT EXISTS ( "
        "    SELECT 1 FROM conversation_messages cm "
        "    WHERE cm.session_id = s.id "
        "      AND cm.created_at > NOW() - ($1 * INTERVAL '1 second') "
        "  ) LIMIT $2",
        idle_seconds, limit,
    )
    return [dict(r) for r in rows]


async def incr_session_messages(
    conn: asyncpg.Connection, session_id: int
) -> None:
    await conn.execute(
        "UPDATE user_sessions SET message_count = message_count + 1 WHERE id = $1",
        session_id,
    )


async def list_session_messages(
    conn: asyncpg.Connection, session_id: int
) -> list[dict]:
    rows = await conn.fetch(
        "SELECT role, content, intent FROM conversation_messages "
        "WHERE session_id = $1 ORDER BY created_at",
        session_id,
    )
    return [dict(r) for r in rows]


# ── actions ──────────────────────────────────────────────
async def insert_action(
    conn: asyncpg.Connection,
    *,
    paper_id: str,
    site_id: str,
    session_id: int | None,
    action_type: str,
    content: dict,
    text_content: str,
) -> int:
    return await conn.fetchval(
        "INSERT INTO user_actions (paper_id, store_id, session_id, action_type, content, text_content) "
        "VALUES ($1, $2, $3, $4, $5, $6) RETURNING id",
        paper_id, site_id, session_id, action_type,
        json.dumps(content), text_content,
    )


async def list_recent_actions(
    conn: asyncpg.Connection, paper_id: str, limit: int = 10
) -> list[dict]:
    rows = await conn.fetch(
        "SELECT action_type, content, text_content, created_at "
        "FROM user_actions WHERE paper_id = $1 "
        "ORDER BY created_at DESC LIMIT $2",
        paper_id, limit,
    )
    return [dict(r) for r in rows]
