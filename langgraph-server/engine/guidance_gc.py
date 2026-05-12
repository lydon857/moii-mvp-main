"""W4 F3 (#96) — Guidance 孤儿 session GC

防御场景：用户关桌宠 / 刷新 / 网断 → guidance_state 残留 user_sessions，
新会话拿不到正确状态。每 60s 扫一次 last_ack_at > GUIDANCE_ORPHAN_TIMEOUT_SEC
的 room，转 ended(abandoned) 并 clear。

独立成 task，便于在 main lifespan 启动 / 停止；测试只调 sweep_once()。
"""

from __future__ import annotations

import asyncio
import logging

from core.config import GUIDANCE_ORPHAN_TIMEOUT_SEC
from engine import guidance_fsm, guidance_metrics
from memory import room_store

logger = logging.getLogger(__name__)


async def sweep_once(max_idle_sec: int | None = None) -> dict:
    """单次扫描 + 回收；返回统计 dict（abandoned_count / failed_count / scanned）。

    异常吞咽：单条 room 失败不影响其他；整段失败只打日志。
    """
    timeout = max_idle_sec if max_idle_sec is not None else GUIDANCE_ORPHAN_TIMEOUT_SEC
    stats = {"scanned": 0, "abandoned": 0, "failed": 0}

    try:
        orphans = await room_store.find_orphan_guidance_rooms(max_idle_sec=timeout)
    except Exception as e:
        logger.warning("guidance_gc: find_orphan_guidance_rooms 失败: %s", e)
        return stats

    stats["scanned"] = len(orphans)
    for orphan in orphans:
        room_id = orphan.get("room_id")
        guidance_state = orphan.get("guidance_state") or {}
        fault_id = guidance_state.get("fault_id") or ""
        if not room_id:
            stats["failed"] += 1
            continue
        try:
            payload = await guidance_fsm.abandon_orphan(room_id)
            if payload is not None:
                stats["abandoned"] += 1
                # F3：abandoned 也算一种 timeout 信号，便于 admin 看流失率
                guidance_metrics.record_session_timeout(fault_id)
                logger.info(
                    "guidance_gc: room=%s fault=%s 转 abandoned",
                    room_id, fault_id,
                )
        except Exception as e:
            stats["failed"] += 1
            logger.warning("guidance_gc: abandon_orphan room=%s 失败: %s", room_id, e)

    if stats["scanned"]:
        logger.info("guidance_gc.sweep_once: %s", stats)
    return stats


async def run_forever(interval_sec: int = 60) -> None:
    """常驻 task：每 interval_sec 扫一次。lifespan startup 启动，shutdown 取消。"""
    logger.info(
        "guidance_gc.run_forever 启动 interval=%ss timeout=%ss",
        interval_sec, GUIDANCE_ORPHAN_TIMEOUT_SEC,
    )
    while True:
        try:
            await sweep_once()
        except asyncio.CancelledError:
            logger.info("guidance_gc.run_forever 收到 cancel，退出")
            raise
        except Exception as e:
            logger.warning("guidance_gc.run_forever 循环异常: %s", e)
        await asyncio.sleep(max(5, interval_sec))
