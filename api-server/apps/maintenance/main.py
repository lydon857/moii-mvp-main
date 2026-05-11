"""无盘系统 Mock API — 机位状态 + 报障 + 重启

布局：
- main.py       — routes + lifespan（你在看）
- constants.py  — STATUS_CN 等常量
- models.py     — DDL + seed 数据
- repository.py — 所有 DB 查询
- services.py   — 状态摘要 / 报障 / 重启后台收尾
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

import asyncpg
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from core.app_factory import create_app
from core.db import setup_db, teardown_db
from core.dependencies import get_pool
from core.health import add_health_endpoint

from . import repository as repo
from . import services
from .models import seed_if_empty

DB_NAME = os.getenv("DB_NAME", "dify")


class ReportRequest(BaseModel):
    reason: str = "未说明"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await setup_db(
        app, db_name=DB_NAME,
        ensure_schema=repo.ensure_schema,
        seed=seed_if_empty,
    )
    try:
        yield
    finally:
        await services.tracker.drain()
        await teardown_db(app)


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
    return services.build_machine_status(machine_id, row)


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
        return await services.report_machine_issue(
            conn, machine_id=machine_id, reason=reason
        )


@app.post("/api/machine/{machine_id}/restart", operation_id="machine_restart")
async def restart_machine(
    machine_id: str, pool: asyncpg.Pool = Depends(get_pool)
):
    """重启请求。传入 machine_id 即可。"""
    async with pool.acquire() as conn:
        if await repo.get_machine(conn, machine_id) is None:
            raise HTTPException(status_code=404, detail=f"机器 {machine_id} 不存在")
    return await services.trigger_restart(pool, machine_id)
