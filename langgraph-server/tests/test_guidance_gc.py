"""W4 F3 (#96) — guidance_gc.sweep_once 测试"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from engine import guidance_gc, guidance_metrics


@pytest.fixture(autouse=True)
def _reset_metrics():
    guidance_metrics.reset_all()
    yield
    guidance_metrics.reset_all()


@pytest.mark.asyncio
async def test_sweep_no_orphans():
    with patch(
        "memory.room_store.find_orphan_guidance_rooms",
        new=AsyncMock(return_value=[]),
    ):
        stats = await guidance_gc.sweep_once()
    assert stats == {"scanned": 0, "abandoned": 0, "failed": 0}


@pytest.mark.asyncio
async def test_sweep_abandons_orphans_and_records_metric():
    orphans = [
        {"room_id": "room-A", "guidance_state": {"fault_id": "fault-01"}},
        {"room_id": "room-B", "guidance_state": {"fault_id": "fault-02"}},
    ]
    with (
        patch(
            "memory.room_store.find_orphan_guidance_rooms",
            new=AsyncMock(return_value=orphans),
        ),
        patch(
            "engine.guidance_fsm.abandon_orphan",
            new=AsyncMock(side_effect=[
                {"type": "guidance", "payload": {"ended": True}},
                {"type": "guidance", "payload": {"ended": True}},
            ]),
        ),
    ):
        stats = await guidance_gc.sweep_once(max_idle_sec=300)

    assert stats == {"scanned": 2, "abandoned": 2, "failed": 0}

    # 两个 fault_id 各记一次 timeout
    snap = guidance_metrics.session_timeout.snapshot()
    by_label = {tuple(s["labels"].items()): s["value"] for s in snap}
    assert by_label[(("fault_id", "fault-01"),)] == 1
    assert by_label[(("fault_id", "fault-02"),)] == 1


@pytest.mark.asyncio
async def test_sweep_skips_room_without_room_id():
    orphans = [{"room_id": None, "guidance_state": {"fault_id": "fault-01"}}]
    with (
        patch(
            "memory.room_store.find_orphan_guidance_rooms",
            new=AsyncMock(return_value=orphans),
        ),
        patch(
            "engine.guidance_fsm.abandon_orphan",
            new=AsyncMock(),
        ) as mock_ab,
    ):
        stats = await guidance_gc.sweep_once()

    assert stats == {"scanned": 1, "abandoned": 0, "failed": 1}
    mock_ab.assert_not_awaited()


@pytest.mark.asyncio
async def test_sweep_counts_abandon_failure():
    orphans = [
        {"room_id": "room-A", "guidance_state": {"fault_id": "fault-01"}},
        {"room_id": "room-B", "guidance_state": {"fault_id": "fault-02"}},
    ]
    with (
        patch(
            "memory.room_store.find_orphan_guidance_rooms",
            new=AsyncMock(return_value=orphans),
        ),
        patch(
            "engine.guidance_fsm.abandon_orphan",
            new=AsyncMock(side_effect=[
                RuntimeError("db blip"),
                {"type": "guidance", "payload": {"ended": True}},
            ]),
        ),
    ):
        stats = await guidance_gc.sweep_once()

    assert stats == {"scanned": 2, "abandoned": 1, "failed": 1}


@pytest.mark.asyncio
async def test_sweep_skips_when_orphan_is_already_cleared():
    """abandon_orphan 返回 None（room 已被别处 clear）→ 不计 abandoned，但也不算 failed"""
    orphans = [{"room_id": "room-A", "guidance_state": {"fault_id": "fault-01"}}]
    with (
        patch(
            "memory.room_store.find_orphan_guidance_rooms",
            new=AsyncMock(return_value=orphans),
        ),
        patch(
            "engine.guidance_fsm.abandon_orphan",
            new=AsyncMock(return_value=None),
        ),
    ):
        stats = await guidance_gc.sweep_once()

    assert stats == {"scanned": 1, "abandoned": 0, "failed": 0}


@pytest.mark.asyncio
async def test_sweep_uses_config_default_when_no_arg():
    """不传 max_idle_sec → 用 config.GUIDANCE_ORPHAN_TIMEOUT_SEC"""
    with patch(
        "memory.room_store.find_orphan_guidance_rooms",
        new=AsyncMock(return_value=[]),
    ) as mock_find:
        await guidance_gc.sweep_once()

    assert mock_find.await_args.kwargs["max_idle_sec"] >= 60


@pytest.mark.asyncio
async def test_sweep_returns_zero_when_find_fails():
    with patch(
        "memory.room_store.find_orphan_guidance_rooms",
        new=AsyncMock(side_effect=RuntimeError("pg down")),
    ):
        stats = await guidance_gc.sweep_once()
    assert stats == {"scanned": 0, "abandoned": 0, "failed": 0}
