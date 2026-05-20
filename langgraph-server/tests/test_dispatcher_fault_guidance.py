"""C2 (#91): dispatcher fault → guidance 钩子测试

只测 _try_start_guidance 的分支决策，不跑整个 dispatcher_node。
所有 IO（attach_room / start_guidance / fault_router）都 mock。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from engine.nodes.dispatcher import _try_start_guidance


def _state(**over) -> dict:
    base = {
        "session_id": 42,
        "conversation_id": "conv-abc",
        "machine_id": "PC017",
    }
    base.update(over)
    return base


def _ctx(**over) -> dict:
    base = {"machine_id": "PC017"}
    base.update(over)
    return base


@pytest.mark.asyncio
async def test_no_match_returns_none():
    with patch("engine.fault_router.match_fault", return_value=None):
        result = await _try_start_guidance(_state(), "今天天气真好", _ctx())
    assert result is None


@pytest.mark.asyncio
async def test_missing_session_id_returns_none():
    with patch("engine.fault_router.match_fault", return_value="fault-01"):
        result = await _try_start_guidance(
            _state(session_id=0), "电脑不开机", _ctx()
        )
    assert result is None


@pytest.mark.asyncio
async def test_missing_conversation_id_returns_none():
    with patch("engine.fault_router.match_fault", return_value="fault-01"):
        result = await _try_start_guidance(
            _state(conversation_id=""), "电脑不开机", _ctx()
        )
    assert result is None


@pytest.mark.asyncio
async def test_missing_machine_id_returns_none():
    with patch("engine.fault_router.match_fault", return_value="fault-01"):
        result = await _try_start_guidance(_state(), "电脑不开机", _ctx(machine_id=""))
    assert result is None


@pytest.mark.asyncio
async def test_yaml_load_failure_returns_none():
    from engine.fault_yaml_loader import FaultYAMLNotFound

    with (
        patch("engine.fault_router.match_fault", return_value="fault-99"),
        patch(
            "engine.fault_yaml_loader.load_fault_yaml",
            side_effect=FaultYAMLNotFound("not found"),
        ),
    ):
        result = await _try_start_guidance(_state(), "怪异故障", _ctx())
    assert result is None


@pytest.mark.asyncio
async def test_attach_room_failure_returns_none():
    fake_yaml = {"id": "fault-01", "steps": [{"id": "step-1"}]}
    with (
        patch("engine.fault_router.match_fault", return_value="fault-01"),
        patch("engine.fault_yaml_loader.load_fault_yaml", return_value=fake_yaml),
        patch("memory.room_store.attach_room", new=AsyncMock(return_value=None)),
    ):
        result = await _try_start_guidance(_state(), "电脑不开机", _ctx())
    assert result is None


@pytest.mark.asyncio
async def test_start_guidance_failure_returns_none():
    fake_yaml = {"id": "fault-01", "steps": [{"id": "step-1"}]}
    with (
        patch("engine.fault_router.match_fault", return_value="fault-01"),
        patch("engine.fault_yaml_loader.load_fault_yaml", return_value=fake_yaml),
        patch(
            "memory.room_store.attach_room",
            new=AsyncMock(return_value="room-PC017-conv-abc"),
        ),
        patch(
            "engine.guidance_fsm.start_guidance",
            new=AsyncMock(side_effect=RuntimeError("db down")),
        ),
    ):
        result = await _try_start_guidance(_state(), "电脑不开机", _ctx())
    assert result is None


@pytest.mark.asyncio
async def test_happy_path_returns_guidance_payload():
    fake_yaml = {
        "id": "fault-01",
        "steps": [{"id": "step-1", "instruction": "按电源键"}],
    }
    fake_payload = {
        "type": "guidance.step",
        "data": {"step": {"id": "step-1", "instruction": "按电源键"}},
    }
    with (
        # GUIDANCE_ENABLED 默认 false（core/config.py），_try_start_guidance 会在
        # 入口直接 return None —— 测 happy path 必须显式打开该 flag，否则非 hermetic。
        patch("core.config.GUIDANCE_ENABLED", True),
        patch("engine.fault_router.match_fault", return_value="fault-01"),
        patch("engine.fault_yaml_loader.load_fault_yaml", return_value=fake_yaml),
        patch(
            "memory.room_store.attach_room",
            new=AsyncMock(return_value="room-PC017-conv-abc"),
        ) as mock_attach,
        patch(
            "engine.guidance_fsm.start_guidance",
            new=AsyncMock(return_value=fake_payload),
        ) as mock_start,
    ):
        result = await _try_start_guidance(_state(), "电脑不开机", _ctx())

    assert result is not None
    assert result["success"] is True
    assert result["guidance_payload"] == fake_payload
    assert result["answer"] == "按电源键"

    mock_attach.assert_awaited_once_with(
        session_id=42, machine_no="PC017", conversation_id="conv-abc"
    )
    mock_start.assert_awaited_once()
    kwargs = mock_start.await_args.kwargs
    assert kwargs["room_id"] == "room-PC017-conv-abc"
    assert kwargs["fault_yaml"] is fake_yaml
    assert kwargs["outer_session_id"] == "42"


@pytest.mark.asyncio
async def test_answer_fallback_when_no_instruction():
    fake_yaml = {"id": "fault-01", "steps": [{"id": "step-1"}]}
    fake_payload = {"type": "guidance.step", "data": {"step": {"id": "step-1"}}}
    with (
        patch("core.config.GUIDANCE_ENABLED", True),
        patch("engine.fault_router.match_fault", return_value="fault-01"),
        patch("engine.fault_yaml_loader.load_fault_yaml", return_value=fake_yaml),
        patch(
            "memory.room_store.attach_room",
            new=AsyncMock(return_value="room-x"),
        ),
        patch(
            "engine.guidance_fsm.start_guidance",
            new=AsyncMock(return_value=fake_payload),
        ),
    ):
        result = await _try_start_guidance(_state(), "电脑不开机", _ctx())
    assert "排查" in result["answer"] or "提示" in result["answer"]
