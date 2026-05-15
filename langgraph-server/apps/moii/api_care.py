"""v0.4.1 patch — 余额型主动关怀（极简版）HTTP 端点。

2 个端点：
- GET /v1/care/stream?client_id=<id>     桌宠 SSE 长连接
- GET /v1/care/inspect?client_id=<id>    运维诊断（需 X-Internal-Token）

详细方案：docs/project-management/v0.4/v0.4_patch_care_simple_实施计划.md
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import time

from fastapi import APIRouter, Header, Query
from fastapi.responses import JSONResponse, StreamingResponse

from core.config import (
    CARE_DEBUG_TOKEN,
    CARE_ENABLED,
    CARE_SSE_KEEPALIVE_SEC,
    CARE_SSE_QUEUE_MAXSIZE,
)

from apps.moii.services.care import inspect
from apps.moii.services.care.handler import handle_session

logger = logging.getLogger(__name__)
router = APIRouter()


# 与 apps/moii/tools/billing.py:_validate_client_id 同正则，应对桌宠端误传
# （PC + 1-5 位数字 / VIP + 1-5 位数字，不区分大小写）
_CLIENT_ID_RE = re.compile(r"(?:PC|VIP)\d{1,5}", re.IGNORECASE)


def _normalize_client_id(raw: str | None) -> str | None:
    """规范化 + 校验 client_id；不合法返 None。"""
    cid = (raw or "").strip()
    if not cid or not _CLIENT_ID_RE.fullmatch(cid):
        return None
    return cid.upper()


def _disabled() -> JSONResponse:
    """CARE_ENABLED=false 时对外伪装不存在，跟 nginx /v1/care/inspect 一致。
    具体配置 hint 仅在启动时打日志，不暴露给客户端。"""
    return JSONResponse({"detail": "Not Found"}, status_code=404)


def _bad_client_id() -> JSONResponse:
    return JSONResponse(
        {"code": 400, "error": "client_id 格式不对（应 PC/VIP + 1-5 位数字）"},
        status_code=400,
    )


def _emit_to_queue(queue: asyncio.Queue, payload, sentinel) -> bool:
    """同步把 payload 入队；满了不再 silent drop，而是入 sentinel 关连接。

    返回 True 表示成功 put payload；False 表示因满改入 sentinel（gen 收到后会关）。

    抽出来便于单测（emit 是闭包内函数，外部无法直接验证）。
    """
    try:
        queue.put_nowait(payload)
        return True
    except asyncio.QueueFull:
        pass
    # payload 入队失败 → 改入 sentinel
    try:
        queue.put_nowait(sentinel)
        return False
    except asyncio.QueueFull:
        pass
    # sentinel 也满 → 丢一条最老的（已积压、客户端处理不过来）腾出位置给 sentinel
    try:
        queue.get_nowait()
    except asyncio.QueueEmpty:
        pass
    try:
        queue.put_nowait(sentinel)
    except asyncio.QueueFull:
        pass   # 兜底：done_callback 会再推一次 + gen keepalive 检查 task.done()
    return False


# ── /v1/care/stream ─────────────────────────────────────


@router.get("/v1/care/stream")
async def stream(client_id: str = Query(..., description="桌宠机器号")):
    """SSE 长连接。生命周期 = 用户会话；连接断 = 协程取消 = 状态自动清理。"""
    if not CARE_ENABLED:
        return _disabled()

    cid = _normalize_client_id(client_id)
    if cid is None:
        return _bad_client_id()

    # P1#6 重连风暴防护：同 client_id 仍有活跃旧 task → 先 cancel + await，
    # 防止 N 个客户端 bug 重连导致 N 个旧协程同时调用上游 billing.*
    existing = inspect.get(cid)
    if existing and existing.task and not existing.task.done():
        logger.info("[care_api] client_id=%s 检测到活跃旧 task，先 cancel 再启新会话", cid)
        existing.task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await existing.task
        inspect.unregister(existing)

    queue: asyncio.Queue = asyncio.Queue(maxsize=CARE_SSE_QUEUE_MAXSIZE)
    # session_task 退出 / queue 满都用此 sentinel 唤醒 gen() 退出循环
    _SESSION_DONE = object()

    async def emit(payload: dict) -> None:
        ok = _emit_to_queue(queue, payload, _SESSION_DONE)
        if not ok:
            logger.warning(
                "[care_api] client_id=%s queue full，关闭 SSE 让客户端重连（避免漏推送）", cid,
            )

    session_task = asyncio.create_task(handle_session(cid, emit))
    handle = inspect.register(cid, session_task)

    def _on_session_done(_task: asyncio.Task) -> None:
        # P2#12：协程退出立刻 unregister，不等 keepalive 周期；
        # gen finally 仍会再 unregister 一次（handle 比对会保护，no-op）。
        inspect.unregister(handle)
        try:
            queue.put_nowait(_SESSION_DONE)
        except asyncio.QueueFull:
            pass   # 满了无所谓，gen wait_for 超时后会兜底检查 task.done()

    session_task.add_done_callback(_on_session_done)
    logger.info("[care_api] SSE 连接建立 client_id=%s", cid)

    async def gen():
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=CARE_SSE_KEEPALIVE_SEC)
                except asyncio.TimeoutError:
                    # keepalive 周期：兜底再检查 task 状态，防 sentinel 因 queue 满丢失
                    if session_task.done():
                        logger.info(
                            "[care_api] client_id=%s session_task 已退出，关闭 SSE", cid,
                        )
                        return
                    yield ": keepalive\n\n"
                    continue

                if msg is _SESSION_DONE:
                    logger.info(
                        "[care_api] client_id=%s 收到 session done sentinel，关闭 SSE", cid,
                    )
                    return
                yield f"event: care_notification\ndata: {json.dumps(msg, ensure_ascii=False)}\n\n"
        finally:
            # P1#5：cancel + await，确保 handler 清理跑完再 unregister
            session_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await session_task
            inspect.unregister(handle)
            logger.info("[care_api] SSE 连接关闭 client_id=%s", cid)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── /v1/care/inspect ────────────────────────────────────


@router.get("/v1/care/inspect")
async def inspect_endpoint(
    client_id: str = Query(..., description="桌宠机器号"),
    x_internal_token: str = Header(None, alias="X-Internal-Token"),
):
    """运维诊断：dump 当前协程状态。生产环境 nginx deny 此 location。"""
    if not CARE_ENABLED:
        return _disabled()

    if not CARE_DEBUG_TOKEN or x_internal_token != CARE_DEBUG_TOKEN:
        return JSONResponse({"code": 403, "error": "forbidden"}, status_code=403)

    cid = _normalize_client_id(client_id)
    if cid is None:
        return _bad_client_id()

    snap = inspect.snapshot(cid)
    return {
        "code": 0,
        "data": {
            "session": snap or {"connected": False},
            "process_total_active": inspect.active_count(),
            "now": int(time.time()),
        },
    }
