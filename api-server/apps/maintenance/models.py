"""无盘系统 mock DDL + seed 数据"""
from __future__ import annotations

import random
from datetime import datetime

import asyncpg


DDL = """
CREATE TABLE IF NOT EXISTS pclaw_machines (
    machine_id VARCHAR(32) PRIMARY KEY,
    zone VARCHAR(32) DEFAULT '普通区',
    status VARCHAR(16) DEFAULT 'online',
    ip_address VARCHAR(15) DEFAULT '',
    cpu_usage FLOAT DEFAULT 0,
    memory_usage FLOAT DEFAULT 0,
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS pclaw_tickets (
    id SERIAL PRIMARY KEY,
    ticket_no VARCHAR(32) UNIQUE NOT NULL,
    machine_id VARCHAR(32) NOT NULL,
    reason TEXT NOT NULL,
    status VARCHAR(16) DEFAULT 'pending',
    assigned_to VARCHAR(64) DEFAULT '',
    created_at TIMESTAMP DEFAULT NOW(),
    resolved_at TIMESTAMP
);
"""


STATUS_CN = {
    "online": "在线",
    "offline": "离线",
    "reported": "已报障",
    "restarting": "重启中",
}


async def seed_if_empty(conn: asyncpg.Connection) -> None:
    count = await conn.fetchval("SELECT COUNT(*) FROM pclaw_machines")
    if count:
        return

    machines: list[tuple] = []
    for i in range(1, 11):
        machines.append((
            f"PC{i:03d}", "普通区", "online", f"192.168.1.{i}",
            round(random.uniform(10, 60), 1),
            round(random.uniform(30, 70), 1),
        ))
    for i in range(101, 111):
        machines.append((
            f"PC{i}", "电竞区", "online", f"192.168.1.{i}",
            round(random.uniform(10, 60), 1),
            round(random.uniform(30, 70), 1),
        ))
    for i in range(1, 4):
        machines.append((
            f"VIP{i:02d}", "VIP包间", "online", f"192.168.1.{200 + i}",
            round(random.uniform(10, 60), 1),
            round(random.uniform(30, 70), 1),
        ))

    await conn.executemany(
        "INSERT INTO pclaw_machines (machine_id, zone, status, ip_address, cpu_usage, memory_usage) "
        "VALUES ($1, $2, $3, $4, $5, $6) "
        "ON CONFLICT (machine_id) DO NOTHING",
        machines,
    )

    tickets = [
        ("TK20260327001", "PC003", "蓝屏", "pending", "", None),
        ("TK20260327002", "PC107", "鼠标不动", "resolved", "张师傅", datetime(2026, 3, 27, 10, 30)),
    ]
    await conn.executemany(
        "INSERT INTO pclaw_tickets (ticket_no, machine_id, reason, status, assigned_to, resolved_at) "
        "VALUES ($1, $2, $3, $4, $5, $6) "
        "ON CONFLICT (ticket_no) DO NOTHING",
        tickets,
    )

    await conn.execute(
        "UPDATE pclaw_machines SET status = 'reported' WHERE machine_id = 'PC003'"
    )
