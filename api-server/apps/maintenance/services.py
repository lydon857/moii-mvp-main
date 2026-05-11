"""maintenance 业务逻辑 — 状态摘要 / 报障 / 重启后台收尾"""
from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime

import asyncpg

from core.tasks import TaskTracker

from . import repository as repo
from .constants import STATUS_CN

logger = logging.getLogger("maintenance")

RESTART_DURATION_SEC = 30

tracker = TaskTracker()


def build_machine_status(machine_id: str, row: dict) -> dict:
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


async def report_machine_issue(
    conn: asyncpg.Connection, *, machine_id: str, reason: str
) -> dict:
    """写工单 + 置机器为已报障，返回 Agent 友好响应。

    调用方已确认 machine 存在；本函数只做副作用 + 响应拼装。
    """
    ticket_no = await repo.next_ticket_no(conn, datetime.now().strftime("%Y%m%d"))
    await repo.insert_ticket(conn, ticket_no=ticket_no, machine_id=machine_id, reason=reason)
    await repo.set_machine_reported(conn, machine_id)

    wait_minutes = random.randint(3, 8)
    # summary 是 agent 快速路径直接 return 给用户的文案；不能出现 responder.txt
    # 全局禁止词（"工单"/"客服热线" 等），口径用"报障编号"
    return {
        "summary": f"已报障，编号{ticket_no}，网管预计{wait_minutes}分钟内到",
        "success": True,
        "ticket_no": ticket_no,
        "machine_id": machine_id,
        "reason": reason,
        "estimated_wait_minutes": wait_minutes,
    }


async def _complete_restart_later(
    pool: asyncpg.Pool, machine_id: str, delay: int
) -> None:
    try:
        await asyncio.sleep(delay)
        async with pool.acquire() as conn:
            await repo.complete_restart(conn, machine_id)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.warning(
            "machine %s 重启后台收尾失败（状态留在 restarting）", machine_id, exc_info=True
        )


async def trigger_restart(pool: asyncpg.Pool, machine_id: str) -> dict:
    """发起重启：立刻置 restarting + 派后台任务在 RESTART_DURATION_SEC 后回 online。

    收尾走 `complete_restart`，仅当机器仍在 restarting 时才置 online；
    避免连击 restart 或中间报障被覆盖。
    """
    async with pool.acquire() as conn:
        await repo.set_machine_status(conn, machine_id, "restarting")
    tracker.spawn(_complete_restart_later(pool, machine_id, RESTART_DURATION_SEC))

    return {
        "summary": f"{machine_id}正在重启，请等待约{RESTART_DURATION_SEC}秒",
        "success": True,
        "machine_id": machine_id,
        "message": "重启请求已提交",
    }
