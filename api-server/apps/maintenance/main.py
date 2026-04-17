import os
import random
from contextlib import asynccontextmanager
from datetime import datetime

import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [rid=%(rid)s] %(name)s %(levelname)s %(message)s")

import asyncpg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from core.request_id import install_tracing

# ── Database config ──────────────────────────────────────────────────────────
DB_HOST = os.getenv("DB_HOST", "db_postgres")
DB_PORT = int(os.getenv("DB_PORT", 5432))
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "dify")

pool: asyncpg.Pool | None = None

# ── SQL ──────────────────────────────────────────────────────────────────────
CREATE_TABLES_SQL = """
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


async def seed_data(conn: asyncpg.Connection):
    """Seed initial machines and tickets if the tables are empty."""
    count = await conn.fetchval("SELECT COUNT(*) FROM pclaw_machines")
    if count > 0:
        return

    machines = []
    # 普通区 PC001-PC010
    for i in range(1, 11):
        machines.append((
            f"PC{i:03d}", "普通区", "online", f"192.168.1.{i}",
            round(random.uniform(10, 60), 1),
            round(random.uniform(30, 70), 1),
        ))
    # 电竞区 PC101-PC110
    for i in range(101, 111):
        machines.append((
            f"PC{i}", "电竞区", "online", f"192.168.1.{i}",
            round(random.uniform(10, 60), 1),
            round(random.uniform(30, 70), 1),
        ))
    # VIP包间 VIP01-VIP03
    for i in range(1, 4):
        machines.append((
            f"VIP{i:02d}", "VIP包间", "online", f"192.168.1.{200 + i}",
            round(random.uniform(10, 60), 1),
            round(random.uniform(30, 70), 1),
        ))

    await conn.executemany(
        """INSERT INTO pclaw_machines (machine_id, zone, status, ip_address, cpu_usage, memory_usage)
           VALUES ($1, $2, $3, $4, $5, $6)
           ON CONFLICT (machine_id) DO NOTHING""",
        machines,
    )

    # Seed 2 tickets
    tickets = [
        ("TK20260327001", "PC003", "蓝屏", "pending", "", None),
        ("TK20260327002", "PC107", "鼠标不动", "resolved", "张师傅", datetime(2026, 3, 27, 10, 30)),
    ]
    await conn.executemany(
        """INSERT INTO pclaw_tickets (ticket_no, machine_id, reason, status, assigned_to, resolved_at)
           VALUES ($1, $2, $3, $4, $5, $6)
           ON CONFLICT (ticket_no) DO NOTHING""",
        tickets,
    )

    # Mark PC003 as reported (it has a pending ticket)
    await conn.execute(
        "UPDATE pclaw_machines SET status = 'reported' WHERE machine_id = 'PC003'"
    )


# ── Lifespan ─────────────────────────────────────────────────────────────────
async def _ensure_database() -> None:
    """升级兜底:旧站点已有数据卷会绕过 postgres-init,启动时自动建库。"""
    try:
        sys_conn = await asyncpg.connect(
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD, database="postgres",
        )
    except Exception:
        return
    try:
        exists = await sys_conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", DB_NAME
        )
        if not exists:
            await sys_conn.execute(f'CREATE DATABASE "{DB_NAME}"')
    finally:
        await sys_conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool
    await _ensure_database()
    pool = await asyncpg.create_pool(
        host=DB_HOST, port=DB_PORT,
        user=DB_USER, password=DB_PASSWORD,
        database=DB_NAME,
        min_size=2, max_size=10,
    )
    async with pool.acquire() as conn:
        await conn.execute(CREATE_TABLES_SQL)
        await seed_data(conn)
    yield
    await pool.close()


app = FastAPI(title="无盘系统 Mock API", lifespan=lifespan)
install_tracing(app)


# ── Endpoints ────────────────────────────────────────────────────────────────
@app.get("/api/machine/{machine_id}", operation_id="machine_status")
async def get_machine_status(machine_id: str):
    """查询机器状态"""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM pclaw_machines WHERE machine_id = $1", machine_id
        )
    if row is None:
        raise HTTPException(status_code=404, detail=f"机器 {machine_id} 不存在")

    cpu = round(row["cpu_usage"], 1)
    mem = round(row["memory_usage"], 1)
    status_map = {
        "online": "在线",
        "offline": "离线",
        "reported": "已报障",
        "restarting": "重启中",
    }
    status_cn = status_map.get(row["status"], row["status"])

    return {
        "summary": f"机器{machine_id}状态：{status_cn}，CPU {cpu}%，内存 {mem}%",
        "machine_id": machine_id,
        "zone": row["zone"],
        "status": row["status"],
        "ip_address": row["ip_address"],
        "cpu_usage": cpu,
        "memory_usage": mem,
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
    }


class ReportRequest(BaseModel):
    reason: str = "未说明"


@app.post("/api/machine/{machine_id}/report", operation_id="report_issue")
async def report_issue(machine_id: str, body: ReportRequest = None):
    """报障。传入 machine_id 和 reason（故障原因）。"""
    reason = body.reason if body else "未说明"
    async with pool.acquire() as conn:
        machine = await conn.fetchrow(
            "SELECT machine_id FROM pclaw_machines WHERE machine_id = $1", machine_id
        )
        if machine is None:
            raise HTTPException(status_code=404, detail=f"机器 {machine_id} 不存在")

        today = datetime.now().strftime("%Y%m%d")
        prefix = f"TK{today}"
        last = await conn.fetchval(
            "SELECT ticket_no FROM pclaw_tickets WHERE ticket_no LIKE $1 ORDER BY ticket_no DESC LIMIT 1",
            f"{prefix}%",
        )
        seq = (int(last[-3:]) + 1) if last else 1
        ticket_no = f"{prefix}{seq:03d}"

        await conn.execute(
            """INSERT INTO pclaw_tickets (ticket_no, machine_id, reason, status)
               VALUES ($1, $2, $3, 'pending')""",
            ticket_no, machine_id, reason,
        )
        await conn.execute(
            "UPDATE pclaw_machines SET status = 'reported', updated_at = NOW() WHERE machine_id = $1",
            machine_id,
        )

    wait_minutes = random.randint(3, 8)
    return {
        "summary": f"已报障，工单号{ticket_no}，网管预计{wait_minutes}分钟内到",
        "success": True,
        "ticket_no": ticket_no,
        "machine_id": machine_id,
        "reason": reason,
        "estimated_wait_minutes": wait_minutes,
    }


@app.post("/api/machine/{machine_id}/restart", operation_id="machine_restart")
async def restart_machine(machine_id: str):
    """重启请求。传入 machine_id 即可。"""
    async with pool.acquire() as conn:
        machine = await conn.fetchrow(
            "SELECT machine_id FROM pclaw_machines WHERE machine_id = $1", machine_id
        )
        if machine is None:
            raise HTTPException(status_code=404, detail=f"机器 {machine_id} 不存在")

        # Set to restarting, then immediately back to online (simulated)
        await conn.execute(
            "UPDATE pclaw_machines SET status = 'restarting', updated_at = NOW() WHERE machine_id = $1",
            machine_id,
        )
        await conn.execute(
            "UPDATE pclaw_machines SET status = 'online', updated_at = NOW() WHERE machine_id = $1",
            machine_id,
        )

    return {
        "summary": f"{machine_id}正在重启，请等待约30秒",
        "success": True,
        "machine_id": machine_id,
        "message": "重启请求已提交",
    }


@app.get("/health")
async def health():
    """健康检查"""
    try:
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        return {"status": "ok", "service": "maintenance", "database": "connected"}
    except Exception:
        return {"status": "degraded", "service": "maintenance", "database": "disconnected"}
