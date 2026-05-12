"""W4 F1 (#96) — feature flags 测试

主要验证 GUIDANCE_ENABLED=false 时 dispatcher._try_start_guidance 直接返回 None。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from engine.nodes.dispatcher import _try_start_guidance


def _state() -> dict:
    return {"session_id": 42, "conversation_id": "conv-x"}


def _ctx() -> dict:
    return {"machine_id": "PC017"}


@pytest.mark.asyncio
async def test_guidance_disabled_short_circuits_before_match():
    """flag=false → 不调 fault_router.match_fault，直接返回 None"""
    with (
        patch("core.config.GUIDANCE_ENABLED", False),
        patch("engine.fault_router.match_fault") as mock_match,
    ):
        result = await _try_start_guidance(_state(), "电脑不开机", _ctx())

    assert result is None
    mock_match.assert_not_called()


@pytest.mark.asyncio
async def test_guidance_enabled_runs_normal_flow():
    """flag=true 走原 C2 路径（依赖 router 命中→attach→start）"""
    fake_yaml = {"id": "fault-01", "steps": [{"id": "step-1", "instruction": "x"}]}
    with (
        patch("core.config.GUIDANCE_ENABLED", True),
        patch("engine.fault_router.match_fault", return_value="fault-01"),
        patch("engine.fault_yaml_loader.load_fault_yaml", return_value=fake_yaml),
        patch(
            "memory.room_store.attach_room",
            new=AsyncMock(return_value="room-PC017-conv-x"),
        ),
        patch(
            "engine.guidance_fsm.start_guidance",
            new=AsyncMock(return_value={
                "type": "guidance",
                "data": {"step": {"instruction": "按电源"}},
            }),
        ),
    ):
        result = await _try_start_guidance(_state(), "电脑不开机", _ctx())

    assert result is not None
    assert result["success"] is True
    assert "guidance_payload" in result


def test_config_flags_default_values():
    """sanity check：默认值是否符合预期（避免不小心把默认改翻）"""
    import core.config as cfg
    # 首次部署默认关闭，部署侧显式打开做灰度
    assert cfg.GUIDANCE_ENABLED is False
    assert cfg.ACTION_SCRIPT_ENABLED is False
    assert cfg.LIVEKIT_ENABLED is False  # H0 上之前默认关
    assert cfg.RAG_BACKEND in {"dify", "local", "none"}
    assert cfg.GUIDANCE_ORPHAN_TIMEOUT_SEC >= 60
