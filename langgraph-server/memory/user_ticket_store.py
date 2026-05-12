"""W4 F2 (#96) — user_tickets 工单表读写

与 escalate_events 的关系：
- escalate_events 是事件流水（每次升级一条，自动写）
- user_tickets    是工单（一个 ticket 可能合并 N 条 events，含人工创建路径）

W4 工单产生路径：
1. guidance escalate → 自动 create_ticket（reason=YAML.escalate.suggested_action）
2. action_script 失败 → 自动 create_ticket（execution_mode=auto, script_result=...）
3. 后台人工 → 直接 INSERT，绕过本模块

字段语义：
- ticket_no       : 业务工单号（TK20260422001 类，外部系统对账用）
- paper_id        : 客户卡号
- site_id         : 门店 id（多店隔离）
- machine_no      : 客户机号
- reason          : 工单标题（人话）
- status          : pending → assigned → resolved → closed | cancelled
- session_id      : 关联 user_sessions.id
- fault_id        : YAML id（W4 自动工单必填）
- step_ids        : 用户走过的 step（JSONB 列表）
- execution_mode  : guided | auto | hybrid
- script_result   : action_script 执行结果摘要 JSONB
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from core.db_pool import get_pool

logger = logging.getLogger(__name__)


VALID_STATUS = {"pending", "assigned", "resolved", "closed", "cancelled"}
VALID_MODES = {"guided", "auto", "hybrid"}


def gen_ticket_no(now: datetime | None = None) -> str:
    """生成业务工单号 TK + YYYYMMDD + HHMMSS + 4 位随机后缀。

    原始精度到秒，同秒并发会撞 ticket_no UNIQUE 约束 → create_ticket 吞异常返 None
    → 工单静默丢。加 4 位随机后缀把碰撞概率降到 1/10000，同秒即便多并发也够用。
    """
    import secrets
    t = now or datetime.now(timezone.utc)
    suffix = secrets.randbelow(10000)
    return f"TK{t.strftime('%Y%m%d%H%M%S')}{suffix:04d}"


async def create_ticket(
    *,
    site_id: str,
    reason: str,
    paper_id: str | None = None,
    machine_no: str | None = None,
    session_id: int | None = None,
    fault_id: str | None = None,
    step_ids: list[str] | None = None,
    execution_mode: str | None = None,
    script_result: dict | None = None,
    ticket_no: str | None = None,
) -> int | None:
    """写一条 pending 工单；返回 id；DB 不可用 / 必填缺失返回 None。"""
    if not site_id or not reason:
        logger.warning("create_ticket: 缺 site_id/reason, skip")
        return None
    if execution_mode and execution_mode not in VALID_MODES:
        raise ValueError(f"invalid execution_mode: {execution_mode!r}")

    ticket_no = ticket_no or gen_ticket_no()
    step_ids_json = json.dumps(list(step_ids or []))
    script_result_json = (
        json.dumps(script_result, ensure_ascii=False)
        if script_result is not None else None
    )

    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO user_tickets (
                    ticket_no, paper_id, site_id, machine_no, reason,
                    session_id, fault_id, step_ids,
                    execution_mode, script_result,
                    status
                ) VALUES (
                    $1, $2, $3, $4, $5,
                    $6, $7, $8::jsonb,
                    $9, $10::jsonb,
                    'pending'
                )
                RETURNING id
                """,
                ticket_no, paper_id, site_id, machine_no, reason,
                session_id, fault_id, step_ids_json,
                execution_mode, script_result_json,
            )
        return int(row["id"]) if row else None
    except Exception as e:
        logger.warning("create_ticket 失败 site=%s reason=%s: %s", site_id, reason, e)
        return None


async def get_ticket(ticket_id: int) -> dict | None:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM user_tickets WHERE id = $1",
            ticket_id,
        )
    return _row_to_dict(row) if row else None


async def list_tickets(
    *,
    site_id: str,
    status: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """管理后台：按 site_id 拉工单，可按 status 过滤"""
    if not site_id:
        return []
    if status and status not in VALID_STATUS:
        raise ValueError(f"invalid status: {status!r}")

    pool = await get_pool()
    async with pool.acquire() as conn:
        if status:
            rows = await conn.fetch(
                """
                SELECT * FROM user_tickets
                 WHERE site_id = $1 AND status = $2
                 ORDER BY created_at DESC
                 LIMIT $3
                """,
                site_id, status, limit,
            )
        else:
            rows = await conn.fetch(
                """
                SELECT * FROM user_tickets
                 WHERE site_id = $1
                 ORDER BY created_at DESC
                 LIMIT $2
                """,
                site_id, limit,
            )
    return [_row_to_dict(r) for r in rows]


async def update_status(
    ticket_id: int,
    status: str,
    *,
    assigned_to: str | None = None,
) -> bool:
    if status not in VALID_STATUS:
        raise ValueError(f"invalid status: {status!r}")
    resolved_clause = ", resolved_at = NOW()" if status in ("resolved", "closed") else ""

    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            f"""
            UPDATE user_tickets
               SET status      = $2,
                   assigned_to = COALESCE($3, assigned_to),
                   updated_at  = NOW()
                   {resolved_clause}
             WHERE id = $1
            """,
            ticket_id, status, assigned_to,
        )
    return _rowcount(result) > 0


def _row_to_dict(row: Any) -> dict:
    d = dict(row)
    for k in ("step_ids", "script_result"):
        v = d.get(k)
        if isinstance(v, str):
            try:
                d[k] = json.loads(v)
            except json.JSONDecodeError:
                d[k] = None if k == "script_result" else []
    return d


def _rowcount(execute_result: Any) -> int:
    if not isinstance(execute_result, str):
        return 0
    parts = execute_result.split()
    try:
        return int(parts[-1])
    except (ValueError, IndexError):
        return 0
