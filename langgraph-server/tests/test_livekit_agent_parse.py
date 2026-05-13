"""W4 J1 review fix #73 — _parse_participant_meta + barge-in 事件序列测试

参考 livekit-agents 真实 event 顺序验证 5 态 FSM：
    speaking → user_started_speaking → user_speech_committed → agent_started_speaking

原 FSM 白名单不允许 INTERRUPTED → THINKING，打断后状态卡死。
review fix 扩白名单 + identity 解析鲁棒化（site_id 含 `-` 不丢失）。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from apps.moii.services.voice.agent_state import AgentState, AgentStateMachine


# ── identity 解析 ─────────────────────────────────────


def _make_p(identity: str = "", metadata: str = ""):
    return SimpleNamespace(identity=identity, metadata=metadata)


def test_parse_metadata_first():
    """metadata 完整 → 忽略 identity 解析"""
    from apps.moii.services.voice.livekit_agent import _parse_participant_meta

    meta = '{"site_id": "store-1", "machine_no": "PC017", "paper_id": "CARD001"}'
    out = _parse_participant_meta(_make_p(identity="ignored-x-abcd1234", metadata=meta))
    assert out["site_id"] == "store-1"
    assert out["machine_no"] == "PC017"
    assert out["paper_id"] == "CARD001"


def test_parse_identity_site_with_hyphen():
    """review fix #73：`store-1-PC017-abc12345` 要解析成 site=store-1, machine=PC017"""
    from apps.moii.services.voice.livekit_agent import _parse_participant_meta

    out = _parse_participant_meta(_make_p(identity="store-1-PC017-abc12345"))
    assert out["site_id"] == "store-1"
    assert out["machine_no"] == "PC017"
    assert out["paper_id"] == ""


def test_parse_identity_no_uuid_suffix():
    """identity 没 uuid8 后缀也能解析"""
    from apps.moii.services.voice.livekit_agent import _parse_participant_meta

    out = _parse_participant_meta(_make_p(identity="my-site-PC01"))
    assert out["site_id"] == "my-site"
    assert out["machine_no"] == "PC01"


def test_parse_identity_simple_no_hyphen_site():
    """无 `-` 的 site_id 也正常"""
    from apps.moii.services.voice.livekit_agent import _parse_participant_meta

    out = _parse_participant_meta(_make_p(identity="site-machine-12345678"))
    assert out["site_id"] == "site"
    assert out["machine_no"] == "machine"


def test_parse_identity_pathological_all_one_token():
    """identity 没任何分隔符 → 当 site_id，machine_no 空"""
    from apps.moii.services.voice.livekit_agent import _parse_participant_meta

    out = _parse_participant_meta(_make_p(identity="solitary"))
    assert out["site_id"] == "solitary"
    assert out["machine_no"] == ""


def test_parse_empty_participant():
    from apps.moii.services.voice.livekit_agent import _parse_participant_meta

    out = _parse_participant_meta(_make_p())
    assert out == {"site_id": "", "machine_no": "", "paper_id": ""}


def test_parse_malformed_metadata_falls_back_to_identity():
    """metadata 非 JSON → 走 identity 兜底"""
    from apps.moii.services.voice.livekit_agent import _parse_participant_meta

    out = _parse_participant_meta(_make_p(
        identity="store-1-PC017-deadbeef",
        metadata="not-json-at-all",
    ))
    assert out["site_id"] == "store-1"
    assert out["machine_no"] == "PC017"


def test_parse_partial_metadata_supplements_with_identity():
    """metadata 只有 paper_id → site/machine 仍从 identity 兜底"""
    from apps.moii.services.voice.livekit_agent import _parse_participant_meta

    out = _parse_participant_meta(_make_p(
        identity="store-1-PC017-deadbeef",
        metadata='{"paper_id": "CARD001"}',
    ))
    assert out["site_id"] == "store-1"
    assert out["machine_no"] == "PC017"
    assert out["paper_id"] == "CARD001"


# ── barge-in 事件序列 ────────────────────────────────


@pytest.mark.asyncio
async def test_barge_in_event_sequence_completes_without_blocking():
    """review fix #73 主场景：
    speaking → (user_started_speaking) → interrupted
             → (user_speech_committed) → thinking
             → (agent_started_speaking) → speaking

    原 FSM 白名单 INTERRUPTED→THINKING 非法，会卡在 interrupted。
    """
    fsm = AgentStateMachine()

    # 模拟正常进入 speaking
    assert await fsm.transition(AgentState.LISTENING)
    assert await fsm.transition(AgentState.THINKING)
    assert await fsm.transition(AgentState.SPEAKING)
    assert fsm.state == AgentState.SPEAKING

    # barge-in：用户在 TTS 播放中开口
    assert await fsm.transition(AgentState.INTERRUPTED)
    assert fsm.state == AgentState.INTERRUPTED

    # 用户说完 → committed 事件 → handler 推 THINKING（fix 前此处返 False）
    ok = await fsm.transition(AgentState.THINKING)
    assert ok is True, "INTERRUPTED → THINKING 应合法（review fix）"

    # LLM 返回 → agent_started_speaking → SPEAKING
    assert await fsm.transition(AgentState.SPEAKING)
    assert fsm.state == AgentState.SPEAKING


@pytest.mark.asyncio
async def test_interrupted_can_also_go_speaking_directly():
    """某些 livekit-agents 版本可能 agent_started_speaking 比 committed 先到"""
    fsm = AgentStateMachine()
    await fsm.transition(AgentState.LISTENING)
    await fsm.transition(AgentState.THINKING)
    await fsm.transition(AgentState.SPEAKING)
    await fsm.transition(AgentState.INTERRUPTED)

    assert await fsm.transition(AgentState.SPEAKING)
    assert fsm.state == AgentState.SPEAKING


@pytest.mark.asyncio
async def test_interrupted_still_allows_listening_and_idle():
    """原行为保留"""
    fsm = AgentStateMachine()
    await fsm.transition(AgentState.LISTENING)
    await fsm.transition(AgentState.THINKING)
    await fsm.transition(AgentState.SPEAKING)
    await fsm.transition(AgentState.INTERRUPTED)

    assert await fsm.transition(AgentState.LISTENING)
    assert fsm.state == AgentState.LISTENING
