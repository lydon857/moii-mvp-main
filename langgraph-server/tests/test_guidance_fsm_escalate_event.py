"""W4 E1 (#93): handle_ack escalate 分支会写 escalate_events 并把 id 注入 payload。"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from engine import guidance_fsm


def _yaml() -> dict:
    return {
        "id": "fault-01",
        "title": "电脑不开机",
        "steps": [
            {"id": "step-1", "instruction": "按电源", "buttons": [
                {"id": "ok", "label": "好了", "result": "success"},
                {"id": "esc", "label": "喊网管", "result": "escalate"},
            ]},
        ],
        "escalate": {
            "summary": "已记录",
            "voice_summary": "已记录",
            "suggested_action": "现场查电源",
        },
    }


def _state_in_db() -> dict:
    return {
        "session_id": "g-fault-01-xxx",
        "fsm_state": "waiting_user",
        "fault_id": "fault-01",
        "current_step_id": "step-1",
        "current_step_index": 1,
        "step_total": 1,
        "tried_step_ids": [],
        "retry_count_current_step": 0,
        "started_at": "2026-04-22T10:00:00Z",
        "last_attempt_id": None,
        "last_payload": None,
    }


def _row_with_state(state: dict) -> dict:
    return {
        "session_id": 42,  # user_sessions.id
        "room_id": "room-PC017-conv-abc",
        "guidance_state": state,
    }


@pytest.mark.asyncio
async def test_escalate_writes_event_and_threads_id_into_payload():
    yaml = _yaml()
    state = _state_in_db()

    with (
        patch(
            "memory.room_store.get_room_by_id",
            new=AsyncMock(return_value=_row_with_state(state)),
        ),
        patch("memory.room_store.update_guidance_state", new=AsyncMock(return_value=True)),
        patch("memory.room_store.clear_guidance_state", new=AsyncMock(return_value=True)),
        patch(
            "memory.escalate_store.create_event",
            new=AsyncMock(return_value=9001),
        ) as mock_create,
    ):
        payload = await guidance_fsm.handle_ack(
            room_id="room-PC017-conv-abc",
            step_id="step-1",
            attempt_id="att-1",
            result="escalate",
            machine_no="PC017",
            fault_yaml=yaml,
            outer_session_id="42",
        )

    assert payload["type"] == "escalate"
    assert payload["payload"]["escalate_event_id"] == 9001
    assert payload["payload"]["fault_id"] == "fault-01"
    assert payload["payload"]["machine_no"] == "PC017"
    assert payload["payload"]["suggested_action"] == "现场查电源"

    mock_create.assert_awaited_once()
    kw = mock_create.await_args.kwargs
    assert kw["session_id"] == 42
    assert kw["room_id"] == "room-PC017-conv-abc"
    assert kw["fault_id"] == "fault-01"
    assert kw["machine_no"] == "PC017"
    assert kw["suggested_action"] == "现场查电源"
    assert isinstance(kw["tried_step_ids"], list)
    assert isinstance(kw["duration_sec"], int)
    assert kw["duration_sec"] >= 0


@pytest.mark.asyncio
async def test_escalate_db_failure_returns_event_id_zero():
    """create_event 返回 None → payload.escalate_event_id == 0 不抛异常。"""
    yaml = _yaml()
    state = _state_in_db()

    with (
        patch(
            "memory.room_store.get_room_by_id",
            new=AsyncMock(return_value=_row_with_state(state)),
        ),
        patch("memory.room_store.update_guidance_state", new=AsyncMock(return_value=True)),
        patch("memory.room_store.clear_guidance_state", new=AsyncMock(return_value=True)),
        patch("memory.escalate_store.create_event", new=AsyncMock(return_value=None)),
    ):
        payload = await guidance_fsm.handle_ack(
            room_id="room-PC017-conv-abc",
            step_id="step-1",
            attempt_id="att-1",
            result="escalate",
            machine_no="PC017",
            fault_yaml=yaml,
        )

    assert payload["type"] == "escalate"
    assert payload["payload"]["escalate_event_id"] == 0


@pytest.mark.asyncio
async def test_non_escalate_does_not_write_event():
    """ended/step/prompt 分支不应触发 create_event。"""
    yaml = _yaml()
    state = _state_in_db()

    with (
        patch(
            "memory.room_store.get_room_by_id",
            new=AsyncMock(return_value=_row_with_state(state)),
        ),
        patch("memory.room_store.update_guidance_state", new=AsyncMock(return_value=True)),
        patch("memory.room_store.clear_guidance_state", new=AsyncMock(return_value=True)),
        patch("memory.escalate_store.create_event", new=AsyncMock()) as mock_create,
    ):
        payload = await guidance_fsm.handle_ack(
            room_id="room-PC017-conv-abc",
            step_id="step-1",
            attempt_id="att-1",
            result="success",  # → ended(resolved)
            machine_no="PC017",
            fault_yaml=yaml,
        )

    assert payload["type"] == "guidance"
    assert payload["payload"]["ended"] is True
    mock_create.assert_not_awaited()


def test_calc_duration_sec_handles_bad_input():
    assert guidance_fsm._calc_duration_sec(None) == 0
    assert guidance_fsm._calc_duration_sec("") == 0
    assert guidance_fsm._calc_duration_sec("not-a-date") == 0
    # 合理输入：返回非负整数
    assert guidance_fsm._calc_duration_sec("2026-04-22T10:00:00Z") >= 0
