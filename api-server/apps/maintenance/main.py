"""无盘系统 Mock API — 机位状态 + 报障 + 重启"""
from __future__ import annotations

import random
from contextlib import asynccontextmanager
from datetime import datetime

import asyncpg
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from core.app_factory import create_app
from core.db import create_pool, ensure_database
from core.dependencies import get_pool
from core.health import add_health_endpoint

from . import repository as repo
from .models import STATUS_CN


class ReportRequest(BaseModel):
    reason: str = "未说明"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ensure_database()
    app.state.pool = await create_pool()
    async with app.state.pool.acquire() as conn:
        await repo.ensure_schema(conn)
        await repo.seed_if_empty(conn)
    yield
    await app.state.pool.close()


app = create_app(title="无盘系统 Mock API", lifespan=lifespan)
add_health_endpoint(app, service="maintenance", has_db=True)


@app.get("/api/machine/{machine_id}", operation_id="machine_status")
async def get_machine_status(
    machine_id: str, pool: asyncpg.Pool = Depends(get_pool)
):
    """查询机器状态"""
    async with pool.acquire() as conn:
        row = await repo.get_machine(conn, machine_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"机器 {machine_id} 不存在")

    cpu = round(row["cpu_usage"], 1)
    mem = round(row["memory_usage"], 1)
    status_cn = STATUS_CN.get(row["status"], row["status"])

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


@app.post("/api/machine/{machine_id}/report", operation_id="report_issue")
async def report_issue(
    machine_id: str,
    body: ReportRequest | None = None,
    pool: asyncpg.Pool = Depends(get_pool),
):
    """报障。传入 machine_id 和 reason（故障原因）。"""
    reason = body.reason if body else "未说明"
    async with pool.acquire() as conn:
        if await repo.get_machine(conn, machine_id) is None:
            raise HTTPException(status_code=404, detail=f"机器 {machine_id} 不存在")

        ticket_no = await repo.next_ticket_no(conn, datetime.now().strftime("%Y%m%d"))
        await repo.insert_ticket(conn, ticket_no=ticket_no, machine_id=machine_id, reason=reason)
        await repo.set_machine_reported(conn, machine_id)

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
async def restart_machine(
    machine_id: str, pool: asyncpg.Pool = Depends(get_pool)
):
    """重启请求。传入 machine_id 即可。"""
    async with pool.acquire() as conn:
        if await repo.get_machine(conn, machine_id) is None:
            raise HTTPException(status_code=404, detail=f"机器 {machine_id} 不存在")
        await repo.set_machine_status(conn, machine_id, "restarting")
        await repo.set_machine_status(conn, machine_id, "online")

    return {
        "summary": f"{machine_id}正在重启，请等待约30秒",
        "success": True,
        "machine_id": machine_id,
        "message": "重启请求已提交",
    }
