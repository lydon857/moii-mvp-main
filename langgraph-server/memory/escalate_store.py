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

# 合法状态转移矩阵：from → { allowed_to }
# 防止 closed/cancelled 被错误改回 pending/dispatched（已处理工单被重开 = 脏数据）。
# pending 是新建默认态，任何活动状态都可进入；终态只能保持 idempotent（= 自己）。
VALID_TRANSITIONS: dict[str, set[str]] = {
    "pending":    {"dispatched", "closed", "cancelled", "pending"},
    "dispatched": {"closed", "cancelled", "dispatched"},
    "closed":     {"closed"},     # 终态
    "cancelled":  {"cancelled"},  # 终态
}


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
    client_attempt_id: str | None = None,
) -> int | None:
    """写一条 pending escalate event；成功返回 id，DB 不可用返回 None。

    幂等：传 client_attempt_id 时按 (room_id, client_attempt_id) 去重，
    重复派单时 ON CONFLICT 不插入新行，改为 SELECT 已有 id 返回。
    防止 handle_ack 写表后 clear_guidance_state 失败导致客户端同 attempt 重试重复派单。

    任何异常吞掉只打日志：escalate 是 best-effort，guidance 主流程不能阻塞。
    """
    if not room_id or not fault_id:
        logger.warning("create_event: 缺 room_id/fault_id, skip")
        return None
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            # 先尝试 INSERT；遇 unique 冲突（同 room+attempt 已存在）返回 NULL，
            # 然后 SELECT 已有行的 id 回写——保证客户端重试拿到同一个 escalate_event_id
            row = await conn.fetchrow(
                """
                INSERT INTO escalate_events (
                    session_id, room_id, fault_id, machine_no,
                    game, error,
                    tried_step_ids, duration_sec, suggested_action,
                    status, client_attempt_id
                ) VALUES (
                    $1, $2, $3, $4,
                    $5, $6,
                    $7::jsonb, $8, $9,
                    'pending', $10
                )
                ON CONFLICT (room_id, client_attempt_id)
                    WHERE client_attempt_id IS NOT NULL
                    DO NOTHING
                RETURNING id
                """,
                session_id, room_id, fault_id, machine_no,
                game, error,
                json.dumps(list(tried_step_ids or [])),
                int(duration_sec or 0),
                suggested_action or "",
                client_attempt_id,
            )
            if row is not None:
                return int(row["id"])
            # ON CONFLICT DO NOTHING 命中：取已有行 id（仅 client_attempt_id 非空时可能命中）
            if client_attempt_id:
                existing = await conn.fetchrow(
                    "SELECT id FROM escalate_events "
                    "WHERE room_id = $1 AND client_attempt_id = $2",
                    room_id, client_attempt_id,
                )
                if existing:
                    logger.info(
                        "create_event: 命中幂等键 room=%s attempt=%s 复用 id=%s",
                        room_id, client_attempt_id, existing["id"],
                    )
                    return int(existing["id"])
            return None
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
    """通用状态机推进（pending → dispatched → closed / cancelled）。

    用 VALID_TRANSITIONS 校验转移合法性；SQL WHERE 子句里也带 from_status 条件，
    保证同一行被并发更新时只有第一个生效（第二个 rowcount=0 返回 False）。
    若起始状态是终态或转移不合法，返回 False，不抛异常。
    """
    if status not in VALID_STATUS:
        raise ValueError(f"invalid status: {status!r}")
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT status FROM escalate_events WHERE id = $1",
            event_id,
        )
        if row is None:
            return False
        cur_status: str = row["status"]
        if status not in VALID_TRANSITIONS.get(cur_status, set()):
            logger.warning(
                "escalate update_status refused: id=%s %s→%s not allowed",
                event_id, cur_status, status,
            )
            return False
        # 带 from_status 防并发
        result = await conn.execute(
            "UPDATE escalate_events SET status = $2 WHERE id = $1 AND status = $3",
            event_id, status, cur_status,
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
