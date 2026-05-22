"""S3 余额嗅探 — care 主动关怀（proactive push，桌宠 SSE 会话）。

handle_session 协程 = /v1/care/stream 的核心：反查上机用户(billing.session) → 嗅探余额
(billing.balance) → 余额低于 FIRE_THRESHOLD(25 元) 主动 emit care_low_balance 推送，
**不需要用户开口**。区别于"用户查余额"的被动 reply enhancer。

billing.session / billing.balance 走真实工具 + http_helper，respx 只 mock 8圈 HTTP。
care 计时由 conftest CARE env 加速(recheck≈1s, buffer 把 delay 夹到下限)。

happy：balance=20(<25) → 嗅探后主动推送 care_low_balance
edge ：balance=200(>25) → 不推送
"""
from __future__ import annotations

import asyncio
import contextlib
import time

import pytest

from apps.moii.services.care.handler import handle_session

pytestmark = pytest.mark.asyncio


async def _collect_pushes(client_id: str, max_wait: float = 5.0) -> list[dict]:
    """跑 handle_session：轮询到首次推送即返回（happy 快）；到 max_wait 仍无推送则返空
    （edge 等满窗口）。比固定 sleep 稳，CI 慢也不会错过推送窗口。"""
    received: list[dict] = []

    async def emit(payload: dict) -> None:
        received.append(payload)

    task = asyncio.create_task(handle_session(client_id, emit))
    try:
        deadline = time.monotonic() + max_wait
        while time.monotonic() < deadline:
            if received:
                break
            await asyncio.sleep(0.1)
    finally:
        task.cancel()
        with contextlib.suppress(BaseException):
            await task
    return received


async def test_s3_care_low_balance_proactive_push(mock_upstream):
    """余额 20<25 + 上机 → care 主动推送 care_low_balance（用户没开口）。"""
    mock_upstream.balance = 20
    received = await _collect_pushes("PC017")
    assert received, "低余额应主动推送，却没有任何 push"
    assert received[0]["type"] == "care_low_balance", f"推送类型不对：{received[0]}"
    assert received[0]["facts"]["current_balance"] == 20


async def test_s3_care_high_balance_no_push(mock_upstream):
    """余额 200>25（FIRE_THRESHOLD）→ 不主动推送。"""
    mock_upstream.balance = 200
    received = await _collect_pushes("PC017")
    assert received == [], f"高余额不该主动推送：{received}"
