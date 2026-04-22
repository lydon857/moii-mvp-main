"""W4 E1 (#93) — escalate_events 表读写

Guidance FSM 走到 escalate 时落一行：故障类型 + 试过哪些步 + 用时 + 建议动作。
W4 不发外部通知（短信/IM），先写表给管理后台轮询；F2/F3 加 dispatch 路径。

字段语义：
- session_id   : 关联的 user_sessions.id（端到端对账）
- room_id      : guidance 期间的 room（后台可关联回 conversation）
- fault_id     : YAML id（fault-01...）
- machine_no   : 客户机号（PC017）— 报修工单核心字段
- game / error : 预留（W4 不采，G1 之后可能填）
- tried_step_ids: 用户实际走过的 step（不含被跳过的，由 FSM tried_step_ids 来）
- duration_sec : 从 start_guidance 起到 escalate 的实际时长
- suggested_action: YAML escalate.suggested_action（运维上手即知道怎么修）
- status       : pending → dispatched → closed（F2 后接外部）
- external_dispatched_at: 外部系统派单时间戳
"""

from __future__ import annotations

import json
import logging
from typing import Any

from core.db_pool import get_pool

logger = logging.getLogger(__name__)


VALID_STATUS = {"pending", "dispatched", "closed", "cancelled"}


async def create_event(
    *,
    session_id: int | None,
    room_id: str,
    fault_id: str,
    machine_no: str | None,
    tried_step_ids: list[str],
    duration_sec: int,
    suggested_action: str = "",
    game: str | None = None,
    error: str | None = None,
) -> int | None:
    """写一条 pending escalate event；成功返回 id，DB 不可用返回 None。

    任何异常吞掉只打日志：escalate 是 best-effort，guidance 主流程不能阻塞。
    """
    if not room_id or not fault_id:
        logger.warning("create_event: 缺 room_id/fault_id, skip")
        return None
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO escalate_events (
                    session_id, room_id, fault_id, machine_no,
                    game, error,
                    tried_step_ids, duration_sec, suggested_action,
                    status
                ) VALUES (
                    $1, $2, $3, $4,
                    $5, $6,
                    $7::jsonb, $8, $9,
                    'pending'
                )
                RETURNING id
                """,
                session_id, room_id, fault_id, machine_no,
                game, error,
                json.dumps(list(tried_step_ids or [])),
                int(duration_sec or 0),
                suggested_action or "",
            )
        return int(row["id"]) if row else None
    except Exception as e:
        logger.warning("create_event 失败 room=%s fault=%s: %s", room_id, fault_id, e)
        return None


async def get_event(event_id: int) -> dict | None:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM escalate_events WHERE id = $1",
            event_id,
        )
    if row is None:
        return None
    return _row_to_dict(row)


async def list_pending(limit: int = 50, site_session_id: int | None = None) -> list[dict]:
    """管理后台轮询用：按 created_at 倒序拉 pending 事件。

    site_session_id 不为空时只看那一行 session（多店隔离的弱口径，强口径靠
    user_sessions.store_id JOIN，留 F2 接管）。
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        if site_session_id is not None:
            rows = await conn.fetch(
                """
                SELECT * FROM escalate_events
                 WHERE status = 'pending' AND session_id = $1
                 ORDER BY created_at DESC
                 LIMIT $2
                """,
                site_session_id, limit,
            )
        else:
            rows = await conn.fetch(
                """
                SELECT * FROM escalate_events
                 WHERE status = 'pending'
                 ORDER BY created_at DESC
                 LIMIT $1
                """,
                limit,
            )
    return [_row_to_dict(r) for r in rows]


async def mark_dispatched(event_id: int) -> bool:
    """F2 外部派单成功后回调；幂等（已 dispatched 不再写）。"""
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            """
            UPDATE escalate_events
               SET status                 = 'dispatched',
                   external_dispatched_at = NOW()
             WHERE id = $1 AND status = 'pending'
            """,
            event_id,
        )
    return _rowcount(result) > 0


async def update_status(event_id: int, status: str) -> bool:
    """通用状态机推进（pending → dispatched → closed / cancelled）。"""
    if status not in VALID_STATUS:
        raise ValueError(f"invalid status: {status!r}")
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE escalate_events SET status = $2 WHERE id = $1",
            event_id, status,
        )
    return _rowcount(result) > 0


def _row_to_dict(row: Any) -> dict:
    d = dict(row)
    v = d.get("tried_step_ids")
    if isinstance(v, str):
        try:
            d["tried_step_ids"] = json.loads(v)
        except json.JSONDecodeError:
            d["tried_step_ids"] = []
    return d


def _rowcount(execute_result: Any) -> int:
    """asyncpg execute() 返回 'UPDATE 1' / 'INSERT 0 1' 字符串"""
    if not isinstance(execute_result, str):
        return 0
    parts = execute_result.split()
    try:
        return int(parts[-1])
    except (ValueError, IndexError):
        return 0
