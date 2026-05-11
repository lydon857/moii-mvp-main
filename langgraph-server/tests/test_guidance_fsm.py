"""guidance_fsm 单测 — 5 状态 + retry/timeout/escalate + 幂等

运行：
    cd langgraph-server
    python -m pytest tests/test_guidance_fsm.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from engine import guidance_fsm
from engine.guidance_fsm import (
    ENDED_ABANDONED,
    ENDED_RESOLVED,
    InvalidAckResultError,
    InvalidStateError,
    STATE_ENDED,
    STATE_WAITING_USER,
    StepMismatchError,
    build_ended_payload,
    build_escalate_payload,
    build_initial_state,
    build_step_payload,
    transition,
)


# ── fixture: 4 步故障 YAML ────────────────────────

def _make_yaml(step_count: int = 4, *, on_timeout: str = "auto_advance") -> dict:
    return {
        "id": "fault-01",
        "title": "电脑不开机",
        "steps": [
            {
                "id": f"step-{i}",
                "instruction": f"试一下方法 {i}",
                "voice_instruction": f"试方法{i}",
                "timeout_sec": 30,
                "on_timeout": on_timeout,
                "buttons": [
                    {"id": "ok", "label": "搞定", "result": "success"},
                    {"id": "no", "label": "没用", "result": "failed"},
                ],
            }
            for i in range(1, step_count + 1)
        ],
        "escalate": {
            "summary": "已转人工",
            "voice_summary": "已转人工",
            "suggested_action": "现场检查电源线",
        },
    }


# ── build_initial_state ───────────────────────────

def test_initial_state_pushes_step_1_in_waiting_user():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml, yaml_path="skills/fault/01.yaml")
    assert s["fsm_state"] == STATE_WAITING_USER
    assert s["fault_id"] == "fault-01"
    assert s["current_step_id"] == "step-1"
    assert s["current_step_index"] == 1
    assert s["step_total"] == 4
    assert s["tried_step_ids"] == []
    assert s["retry_count_current_step"] == 0
    assert s["yaml_path"] == "skills/fault/01.yaml"
    assert s["session_id"].startswith("guidance-fault-01-")


def test_initial_state_rejects_empty_yaml():
    with pytest.raises(InvalidStateError):
        build_initial_state({"id": "fault-01", "steps": []})
    with pytest.raises(InvalidStateError):
        build_initial_state({"id": "", "steps": [{"id": "s1"}]})


# ── build_step_payload ────────────────────────────

def test_step_payload_shape_matches_a1_schema():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    payload = build_step_payload(
        s, yaml, room_id="room-PC017-c1",
        outer_session_id="outer-1",
    )
    assert payload["type"] == "guidance"
    assert payload["intent"] == "fault"
    assert payload["session_id"] == "outer-1"
    assert payload["room_id"] == "room-PC017-c1"

    p = payload["payload"]
    assert p["session_id"] == s["session_id"]
    assert p["fault_id"] == "fault-01"
    assert p["step_id"] == "step-1"
    assert p["step_index"] == 1
    assert p["step_total"] == 4
    assert p["instruction"] == "试一下方法 1"
    assert p["timeout_sec"] == 30
    assert p["on_timeout"] == "auto_advance"
    assert p["ack_url"] == "/v1/room/room-PC017-c1/ack"
    assert len(p["buttons"]) == 2


def test_step_payload_prompt_again_prepends_hint():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    payload = build_step_payload(
        s, yaml, room_id="room-x",
        prompt_again_hint="再来一次：",
    )
    assert payload["payload"]["instruction"].startswith("再来一次：")


# ── transition: success/skipped 推下一步 ───────────

def test_transition_success_advances_to_next_step():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    new_s, kind = transition(s, yaml, step_id="step-1", result="success")
    assert kind == "step"
    assert new_s["fsm_state"] == STATE_WAITING_USER
    assert new_s["current_step_id"] == "step-2"
    assert new_s["current_step_index"] == 2
    assert "step-1" in new_s["tried_step_ids"]
    assert new_s["retry_count_current_step"] == 0


def test_transition_skipped_also_advances():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    _, kind = transition(s, yaml, step_id="step-1", result="skipped")
    assert kind == "step"


def test_transition_last_step_success_ends_resolved():
    yaml = _make_yaml(2)
    s = build_initial_state(yaml)
    s, _ = transition(s, yaml, step_id="step-1", result="success")
    assert s["current_step_id"] == "step-2"
    new_s, kind = transition(s, yaml, step_id="step-2", result="success")
    assert kind == "ended"
    assert new_s["fsm_state"] == STATE_ENDED


# ── transition: failed retry 循环 + 升级 ───────────

def test_transition_failed_retry_lt_max_self_loops():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    new_s, kind = transition(s, yaml, step_id="step-1", result="failed")
    assert kind == "prompt"  # 追问，不推下一步
    assert new_s["fsm_state"] == STATE_WAITING_USER
    assert new_s["current_step_id"] == "step-1"  # 同步
    assert new_s["retry_count_current_step"] == 1


def test_transition_failed_retry_ge_max_escalates():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    s, _ = transition(s, yaml, step_id="step-1", result="failed")
    assert s["retry_count_current_step"] == 1
    new_s, kind = transition(s, yaml, step_id="step-1", result="failed")
    assert kind == "escalate"
    assert new_s["fsm_state"] == STATE_ENDED
    assert "step-1" in new_s["tried_step_ids"]


# ── transition: timeout × on_timeout ──────────────

def test_transition_timeout_auto_advance_advances():
    yaml = _make_yaml(4, on_timeout="auto_advance")
    s = build_initial_state(yaml)
    new_s, kind = transition(s, yaml, step_id="step-1", result="timeout")
    assert kind == "step"
    assert new_s["current_step_id"] == "step-2"


def test_transition_timeout_prompt_again_self_loops_then_escalates():
    yaml = _make_yaml(4, on_timeout="prompt_again")
    s = build_initial_state(yaml)
    s1, kind1 = transition(s, yaml, step_id="step-1", result="timeout")
    assert kind1 == "prompt"
    assert s1["retry_count_current_step"] == 1
    _, kind2 = transition(s1, yaml, step_id="step-1", result="timeout")
    assert kind2 == "escalate"


# ── transition: 主动 escalate ──────────────────────

def test_transition_explicit_escalate_skips_retry_logic():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    new_s, kind = transition(s, yaml, step_id="step-1", result="escalate")
    assert kind == "escalate"
    assert new_s["fsm_state"] == STATE_ENDED


# ── transition: 校验 ──────────────────────────────

def test_transition_step_mismatch_raises():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    with pytest.raises(StepMismatchError) as exc:
        transition(s, yaml, step_id="step-3", result="success")
    assert exc.value.expected == "step-1"
    assert exc.value.got == "step-3"


def test_transition_invalid_result_raises():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    with pytest.raises(InvalidAckResultError):
        transition(s, yaml, step_id="step-1", result="bogus")


def test_transition_terminal_noop_when_already_ended():
    yaml = _make_yaml(2)
    s = build_initial_state(yaml)
    s, _ = transition(s, yaml, step_id="step-1", result="success")
    s, _ = transition(s, yaml, step_id="step-2", result="success")  # ended
    assert s["fsm_state"] == STATE_ENDED
    # 再 ack 同步 step → terminal_noop（不抛）
    new_s, kind = transition(s, yaml, step_id="step-2", result="success")
    assert kind == "terminal_noop"


# ── ended/escalate payload ────────────────────────

def test_build_ended_payload_default_summary():
    yaml = _make_yaml(2)
    s = build_initial_state(yaml)
    p = build_ended_payload(s, room_id="room-x", ended_reason=ENDED_RESOLVED)
    assert p["type"] == "guidance"
    assert p["payload"]["ended"] is True
    assert p["payload"]["ended_reason"] == "resolved"
    assert p["payload"]["summary"]  # 有兜底文案


def test_build_escalate_payload_carries_yaml_fields():
    yaml = _make_yaml(4)
    s = build_initial_state(yaml)
    s["tried_step_ids"] = ["step-1", "step-2"]
    p = build_escalate_payload(
        s, yaml, room_id="room-x", machine_no="PC017", escalate_event_id=42,
    )
    assert p["type"] == "escalate"
    pl = p["payload"]
    assert pl["escalate_event_id"] == 42
    assert pl["fault_id"] == "fault-01"
    assert pl["machine_no"] == "PC017"
    assert pl["tried_step_ids"] == ["step-1", "step-2"]
    assert pl["suggested_action"] == "现场检查电源线"
    assert pl["summary"] == "已转人工"


# ── DB-bound 包装：start_guidance / handle_ack / 幂等 ──

@pytest.mark.asyncio
async def test_start_guidance_writes_state_and_returns_step_payload():
    yaml = _make_yaml(3)
    with patch.object(guidance_fsm.room_store, "update_guidance_state",
                      new=AsyncMock(return_value=True)) as upd:
        payload = await guidance_fsm.start_guidance(
            room_id="room-PC017-c1", fault_yaml=yaml,
        )
    assert payload["type"] == "guidance"
    assert payload["payload"]["step_id"] == "step-1"
    upd.assert_awaited_once()
    written_state = upd.await_args.args[1]
    assert written_state["fsm_state"] == STATE_WAITING_USER
    assert written_state["last_payload"]["payload"]["step_id"] == "step-1"


@pytest.mark.asyncio
async def test_start_guidance_raises_when_persist_fails():
    """review fix #67：update_guidance_state 返 False 不能吞警告继续返 payload，
    否则客户端拿 step 1 但服务端无 state，下一次 ack 会 no_active_guidance"""
    yaml = _make_yaml(3)
    with patch.object(guidance_fsm.room_store, "update_guidance_state",
                      new=AsyncMock(return_value=False)):
        with pytest.raises(guidance_fsm.PersistenceError):
            await guidance_fsm.start_guidance(
                room_id="room-does-not-exist", fault_yaml=yaml,
            )


@pytest.mark.asyncio
async def test_handle_ack_raises_when_persist_fails_mid_advance():
    """review fix #67：handle_ack 推进中 update 失败也不能吞"""
    yaml = _make_yaml(3)
    initial = build_initial_state(yaml)
    fake_room = {"session_id": 42, "guidance_state": initial}

    with patch.object(guidance_fsm.room_store, "get_room_by_id",
                      new=AsyncMock(return_value=fake_room)), \
         patch.object(guidance_fsm.room_store, "update_guidance_state",
                      new=AsyncMock(return_value=False)), \
         patch.object(guidance_fsm.room_store, "clear_guidance_state",
                      new=AsyncMock(return_value=True)):
        with pytest.raises(guidance_fsm.PersistenceError):
            await guidance_fsm.handle_ack(
                room_id="room-x", step_id="step-1", attempt_id="att-1",
                result="success", machine_no="PC017", fault_yaml=yaml,
            )


@pytest.mark.asyncio
async def test_handle_ack_advances_and_writes_state():
    yaml = _make_yaml(3)
    initial = build_initial_state(yaml)
    fake_room = {"session_id": 42, "guidance_state": initial}

    with patch.object(guidance_fsm.room_store, "get_room_by_id",
                      new=AsyncMock(return_value=fake_room)), \
         patch.object(guidance_fsm.room_store, "update_guidance_state",
                      new=AsyncMock(return_value=True)) as upd, \
         patch.object(guidance_fsm.room_store, "clear_guidance_state",
                      new=AsyncMock(return_value=True)) as clr:
        payload = await guidance_fsm.handle_ack(
            room_id="room-x", step_id="step-1", attempt_id="att-1",
            result="success", machine_no="PC017", fault_yaml=yaml,
        )

    assert payload["payload"]["step_id"] == "step-2"
    upd.assert_awaited_once()
    clr.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_ack_idempotent_replays_last_payload():
    yaml = _make_yaml(3)
    last_payload = {"type": "guidance", "payload": {"step_id": "step-2"}}
    state = build_initial_state(yaml)
    state["last_attempt_id"] = "att-1"
    state["last_payload"] = last_payload
    fake_room = {"session_id": 42, "guidance_state": state}

    with patch.object(guidance_fsm.room_store, "get_room_by_id",
                      new=AsyncMock(return_value=fake_room)), \
         patch.object(guidance_fsm.room_store, "update_guidance_state",
                      new=AsyncMock()) as upd, \
         patch.object(guidance_fsm.room_store, "clear_guidance_state",
                      new=AsyncMock()) as clr:
        payload = await guidance_fsm.handle_ack(
            room_id="room-x", step_id="step-1", attempt_id="att-1",
            result="success", machine_no="PC017", fault_yaml=yaml,
        )

    assert payload is last_payload  # 幂等回放，不重新计算
    upd.assert_not_awaited()
    clr.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_ack_ended_clears_state():
    yaml = _make_yaml(1)  # 单步，ack success 直接 ended
    state = build_initial_state(yaml)
    fake_room = {"session_id": 42, "guidance_state": state}

    # E1 三层幂等：终态分支先 update_guidance_state（落 last_attempt_id/last_payload）
    # 再 clear_guidance_state，确保 clear 失败时入口幂等检查仍能命中重放 last_payload。
    with patch.object(guidance_fsm.room_store, "get_room_by_id",
                      new=AsyncMock(return_value=fake_room)), \
         patch.object(guidance_fsm.room_store, "update_guidance_state",
                      new=AsyncMock(return_value=True)) as upd, \
         patch.object(guidance_fsm.room_store, "clear_guidance_state",
                      new=AsyncMock(return_value=True)) as clr:
        payload = await guidance_fsm.handle_ack(
            room_id="room-x", step_id="step-1", attempt_id="att-1",
            result="success", machine_no="PC017", fault_yaml=yaml,
        )

    assert payload["payload"]["ended"] is True
    assert payload["payload"]["ended_reason"] == "resolved"
    upd.assert_awaited_once()
    clr.assert_awaited_once()
    # 顺序：update 先于 clear
    assert upd.await_args_list[0].args[0] == "room-x"
    upd_state = upd.await_args_list[0].args[1]
    assert upd_state.get("last_attempt_id") == "att-1"
    assert upd_state.get("last_payload") is payload


@pytest.mark.asyncio
async def test_handle_ack_escalate_clears_state_and_returns_escalate_payload():
    yaml = _make_yaml(3)
    state = build_initial_state(yaml)
    fake_room = {"session_id": 42, "guidance_state": state}

    with patch.object(guidance_fsm.room_store, "get_room_by_id",
                      new=AsyncMock(return_value=fake_room)), \
         patch.object(guidance_fsm.room_store, "update_guidance_state",
                      new=AsyncMock(return_value=True)) as upd, \
         patch.object(guidance_fsm.room_store, "clear_guidance_state",
                      new=AsyncMock(return_value=True)) as clr:
        payload = await guidance_fsm.handle_ack(
            room_id="room-x", step_id="step-1", attempt_id="att-1",
            result="escalate", machine_no="PC017", fault_yaml=yaml,
        )

    assert payload["type"] == "escalate"
    assert payload["payload"]["machine_no"] == "PC017"
    upd.assert_awaited_once()
    clr.assert_awaited_once()
    upd_state = upd.await_args_list[0].args[1]
    assert upd_state.get("last_attempt_id") == "att-1"
    assert upd_state.get("last_payload") is payload


@pytest.mark.asyncio
async def test_handle_ack_no_active_guidance_raises():
    with patch.object(guidance_fsm.room_store, "get_room_by_id",
                      new=AsyncMock(return_value=None)):
        with pytest.raises(guidance_fsm.GuidanceFSMError):
            await guidance_fsm.handle_ack(
                room_id="room-x", step_id="step-1", attempt_id="a",
                result="success", machine_no="PC017", fault_yaml=_make_yaml(2),
            )


@pytest.mark.asyncio
async def test_abandon_orphan_clears_and_returns_abandoned_payload():
    yaml = _make_yaml(3)
    state = build_initial_state(yaml)
    fake_room = {"session_id": 42, "guidance_state": state}

    with patch.object(guidance_fsm.room_store, "get_room_by_id",
                      new=AsyncMock(return_value=fake_room)), \
         patch.object(guidance_fsm.room_store, "clear_guidance_state",
                      new=AsyncMock(return_value=True)) as clr:
        payload = await guidance_fsm.abandon_orphan(room_id="room-x")

    assert payload["payload"]["ended"] is True
    assert payload["payload"]["ended_reason"] == ENDED_ABANDONED
    clr.assert_awaited_once()


@pytest.mark.asyncio
async def test_abandon_orphan_returns_none_when_no_guidance():
    with patch.object(guidance_fsm.room_store, "get_room_by_id",
                      new=AsyncMock(return_value=None)):
        assert await guidance_fsm.abandon_orphan(room_id="room-x") is None
