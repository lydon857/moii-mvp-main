"""W4 J1 (#95) — Agent 5 态状态机测试（硬规则 #6）"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from apps.moii.services.voice.agent_state import AgentState, AgentStateMachine


def test_initial_state_is_idle():
    fsm = AgentStateMachine()
    assert fsm.state == AgentState.IDLE


@pytest.mark.asyncio
async def test_legal_transition_commits():
    fsm = AgentStateMachine()
    ok = await fsm.transition(AgentState.LISTENING)
    assert ok is True
    assert fsm.state == AgentState.LISTENING


@pytest.mark.asyncio
async def test_illegal_transition_rejected_without_raise():
    fsm = AgentStateMachine()
    # idle → speaking 非法
    ok = await fsm.transition(AgentState.SPEAKING)
    assert ok is False
    assert fsm.state == AgentState.IDLE


@pytest.mark.asyncio
async def test_same_state_is_noop():
    fsm = AgentStateMachine()
    assert fsm.state == AgentState.IDLE
    ok = await fsm.transition(AgentState.IDLE)
    assert ok is True  # 同态不算失败
    assert fsm.state == AgentState.IDLE


@pytest.mark.asyncio
async def test_full_happy_path_cycle():
    fsm = AgentStateMachine()
    assert await fsm.transition(AgentState.LISTENING)
    assert await fsm.transition(AgentState.THINKING)
    assert await fsm.transition(AgentState.SPEAKING)
    assert await fsm.transition(AgentState.IDLE)
    assert fsm.state == AgentState.IDLE


@pytest.mark.asyncio
async def test_interrupted_path():
    fsm = AgentStateMachine()
    await fsm.transition(AgentState.LISTENING)
    await fsm.transition(AgentState.THINKING)
    await fsm.transition(AgentState.SPEAKING)
    # 用户打断 TTS
    assert await fsm.transition(AgentState.INTERRUPTED)
    # 接着回 listening
    assert await fsm.transition(AgentState.LISTENING)
    assert fsm.state == AgentState.LISTENING


@pytest.mark.asyncio
async def test_observer_called_on_transition():
    fsm = AgentStateMachine()
    observer = AsyncMock()
    fsm.subscribe(observer)

    await fsm.transition(AgentState.LISTENING)
    observer.assert_awaited_once()
    old, new = observer.await_args.args
    assert old == AgentState.IDLE
    assert new == AgentState.LISTENING


@pytest.mark.asyncio
async def test_observer_not_called_on_illegal():
    fsm = AgentStateMachine()
    observer = AsyncMock()
    fsm.subscribe(observer)

    await fsm.transition(AgentState.SPEAKING)  # 非法
    observer.assert_not_awaited()


@pytest.mark.asyncio
async def test_observer_not_called_on_noop():
    fsm = AgentStateMachine()
    observer = AsyncMock()
    fsm.subscribe(observer)

    await fsm.transition(AgentState.IDLE)
    observer.assert_not_awaited()


@pytest.mark.asyncio
async def test_observer_exception_does_not_block_transition():
    fsm = AgentStateMachine()

    async def bad(*_a):
        raise RuntimeError("boom")

    fsm.subscribe(bad)
    # transition 应当成功，observer 异常被吞
    assert await fsm.transition(AgentState.LISTENING)
    assert fsm.state == AgentState.LISTENING
