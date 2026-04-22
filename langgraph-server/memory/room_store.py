"""Room 抽象读写 — W4 B1

Room = user_sessions 的一个 JSONB 扩展视图：
- `room_id` 在 `conversation_id` 之上包一层长期 id，给 guidance FSM + LiveKit 共用
- `guidance_state` / `livekit_state` 挂两个活跃状态（至多 1 个 guidance + 1 个 LK）
- 孤儿 GC（F3）按 `room_updated_at` 扫不活跃 room 清状态

协议：docs/architecture/room_and_guidance_protocol.md

保证：
- 不自建 session — 依赖 intake → user.init 先建 user_sessions 行（拿到 session_id）
- 读写走共享 asyncpg 池（db_pool.get_pool）
- 所有写操作同步更新 `room_updated_at`，供孤儿扫描判定
"""

from __future__ import annotations

import json
import logging
from typing import Any

from core.db_pool import get_pool

logger = logging.getLogger(__name__)


# ── id 生成 ────────────────────────────────────────

def build_room_id(machine_no: str, conversation_id: str) -> str:
    """room_id 生成规则（A2 §1.2）：`room-<machine_no>-<conversation_id>`

    纯函数，不访问 DB。machine_no/conversation_id 需是已 trim 过的非空串，
    否则会产出退化 id（调用方保证）。
    """
    return f"room-{machine_no}-{conversation_id}"


def _default_participants(machine_no: str) -> list[dict]:
    """W4 v0 固定 2 人：user + agent（agent 由 LiveKit Agent 侧补入 identity）"""
    return [
        {"identity": f"user-{machine_no}", "role": "user"},
        {"identity": "agent-moii", "role": "agent"},
    ]


# ── 绑定 / 读取 ────────────────────────────────────

async def attach_room(
    *,
    session_id: int,
    machine_no: str,
    conversation_id: str,
) -> str | None:
    """给已存在的 user_sessions 行补 room_id + participants（幂等）。

    已有 room_id 不覆盖（保持 conversation 生命周期内 id 稳定）。
    返回最终的 room_id；session_id 非法返回 None。
    """
    if not session_id or not machine_no or not conversation_id:
        return None

    room_id = build_room_id(machine_no, conversation_id)
    participants_json = json.dumps(_default_participants(machine_no))

    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT room_id FROM user_sessions WHERE id = $1",
            session_id,
        )
        if row is None:
            logger.warning("attach_room: session_id=%s 不存在", session_id)
            return None
        # 已挂 room 则幂等返回现值，不重写 participants（避免覆盖后续改动）
        if row["room_id"]:
            return row["room_id"]

        await conn.execute(
            """
            UPDATE user_sessions
               SET room_id         = $2,
                   participants    = $3::jsonb,
                   room_updated_at = NOW()
             WHERE id = $1
            """,
            session_id, room_id, participants_json,
        )
    return room_id


async def get_room_by_id(room_id: str) -> dict | None:
    """按 room_id 反查 session 行；返回 dict 含 guidance/livekit 状态（已解析 JSON）。"""
    if not room_id:
        return None
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id AS session_id, paper_id, machine_id, conversation_id,
                   store_id, room_id, participants,
                   guidance_state, livekit_state, room_updated_at
              FROM user_sessions
             WHERE room_id = $1
             ORDER BY id DESC
             LIMIT 1
            """,
            room_id,
        )
    if row is None:
        return None
    return _row_to_dict(row)


async def get_room_by_conversation(conversation_id: str) -> dict | None:
    """按 conversation_id 反查（端侧首次拿 room_id 场景）"""
    if not conversation_id:
        return None
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id AS session_id, paper_id, machine_id, conversation_id,
                   store_id, room_id, participants,
                   guidance_state, livekit_state, room_updated_at
              FROM user_sessions
             WHERE conversation_id = $1
             ORDER BY id DESC
             LIMIT 1
            """,
            conversation_id,
        )
    if row is None:
        return None
    return _row_to_dict(row)


def _row_to_dict(row: Any) -> dict:
    d = dict(row)
    for k in ("participants", "guidance_state", "livekit_state"):
        v = d.get(k)
        if isinstance(v, str):
            try:
                d[k] = json.loads(v)
            except json.JSONDecodeError:
                d[k] = None
    return d


# ── guidance 状态读写 ───────────────────────────────

async def update_guidance_state(room_id: str, state: dict) -> bool:
    """覆写 guidance_state（由 FSM 每次转移调用）。"""
    if not room_id or not isinstance(state, dict):
        return False
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE user_sessions
               SET guidance_state  = $2::jsonb,
                   room_updated_at = NOW()
             WHERE room_id = $1
            """,
            room_id, json.dumps(state, ensure_ascii=False),
        )
    return _rowcount(result) > 0


async def clear_guidance_state(room_id: str) -> bool:
    """guidance 终态（ended/escalated/abandoned）清状态，保留 room_id 本身。"""
    if not room_id:
        return False
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE user_sessions
               SET guidance_state  = NULL,
                   room_updated_at = NOW()
             WHERE room_id = $1
            """,
            room_id,
        )
    return _rowcount(result) > 0


# ── livekit 状态读写 ───────────────────────────────

async def update_livekit_state(room_id: str, state: dict) -> bool:
    """LiveKit Agent 侧上报 join / last_audio_at（协议 §5.3）"""
    if not room_id or not isinstance(state, dict):
        return False
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE user_sessions
               SET livekit_state   = $2::jsonb,
                   room_updated_at = NOW()
             WHERE room_id = $1
            """,
            room_id, json.dumps(state, ensure_ascii=False),
        )
    return _rowcount(result) > 0


async def clear_livekit_state(room_id: str) -> bool:
    """Agent 离房 / 孤儿 GC 清字段。"""
    if not room_id:
        return False
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE user_sessions
               SET livekit_state   = NULL,
                   room_updated_at = NOW()
             WHERE room_id = $1
            """,
            room_id,
        )
    return _rowcount(result) > 0


# ── 孤儿扫描（F3 GC 用） ───────────────────────────

async def find_orphan_guidance_rooms(max_idle_sec: int = 300) -> list[dict]:
    """guidance_state 非空且超过 max_idle_sec 未更新的 room（协议 §2.1）。

    默认 5min 与协议对齐。调用方拿到列表后负责 clear_guidance_state + 记录
    abandoned 原因（详见 F3 实现）。
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id AS session_id, room_id, paper_id, guidance_state,
                   room_updated_at
              FROM user_sessions
             WHERE guidance_state IS NOT NULL
               AND room_updated_at < NOW() - make_interval(secs => $1)
             ORDER BY room_updated_at ASC
             LIMIT 200
            """,
            max_idle_sec,
        )
    return [_row_to_dict(r) for r in rows]


async def find_orphan_livekit_rooms(max_idle_sec: int = 600) -> list[dict]:
    """livekit_state 非空且超过 max_idle_sec 未更新的 room（协议 §5.3）。默认 10min。"""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id AS session_id, room_id, paper_id, livekit_state,
                   room_updated_at
              FROM user_sessions
             WHERE livekit_state IS NOT NULL
               AND room_updated_at < NOW() - make_interval(secs => $1)
             ORDER BY room_updated_at ASC
             LIMIT 200
            """,
            max_idle_sec,
        )
    return [_row_to_dict(r) for r in rows]


# ── 工具 ──────────────────────────────────────────

def _rowcount(execute_result: Any) -> int:
    """解析 asyncpg execute() 返回的 'UPDATE n' / 'INSERT 0 n' 字符串。"""
    if not isinstance(execute_result, str):
        return 0
    parts = execute_result.strip().split()
    if not parts:
        return 0
    try:
        return int(parts[-1])
    except ValueError:
        return 0
