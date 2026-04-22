"""无盘系统 DB 查询层"""
from __future__ import annotations

import asyncpg

from .models import DDL, seed_if_empty


async def ensure_schema(conn: asyncpg.Connection) -> None:
    await conn.execute(DDL)


__all__ = [
    "ensure_schema",
    "seed_if_empty",
    "get_machine",
    "set_machine_status",
    "set_machine_reported",
    "next_ticket_no",
    "insert_ticket",
]


async def get_machine(conn: asyncpg.Connection, machine_id: str) -> dict | None:
    row = await conn.fetchrow(
        "SELECT * FROM pclaw_machines WHERE machine_id = $1", machine_id
    )
    return dict(row) if row else None


async def set_machine_status(
    conn: asyncpg.Connection, machine_id: str, status: str
) -> None:
    await conn.execute(
        "UPDATE pclaw_machines SET status = $2, updated_at = NOW() "
        "WHERE machine_id = $1",
        machine_id, status,
    )


async def set_machine_reported(
    conn: asyncpg.Connection, machine_id: str
) -> None:
    await set_machine_status(conn, machine_id, "reported")


async def next_ticket_no(conn: asyncpg.Connection, date_prefix: str) -> str:
    prefix = f"TK{date_prefix}"
    last = await conn.fetchval(
        "SELECT ticket_no FROM pclaw_tickets WHERE ticket_no LIKE $1 "
        "ORDER BY ticket_no DESC LIMIT 1",
        f"{prefix}%",
    )
    seq = (int(last[-3:]) + 1) if last else 1
    return f"{prefix}{seq:03d}"


async def insert_ticket(
    conn: asyncpg.Connection,
    *,
    ticket_no: str,
    machine_id: str,
    reason: str,
) -> None:
    await conn.execute(
        "INSERT INTO pclaw_tickets (ticket_no, machine_id, reason, status) "
        "VALUES ($1, $2, $3, 'pending')",
        ticket_no, machine_id, reason,
    )
