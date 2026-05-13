"""W4 J1 (#95) — Agent 5 态会话状态机（硬规则 #6）

状态枚举来自 voice_proxy_design.md §5：
    idle → listening → thinking → speaking → (interrupted | idle)

转移规则：
    idle        → listening   (用户开始说话)
    listening   → thinking    (用户停说，进入 STT+LLM)
    thinking    → speaking    (LLM 返回，TTS 开始播)
    speaking    → interrupted (用户在 TTS 期间又开口)
    speaking    → idle        (TTS 播完无人说话)
    interrupted → listening   (打断后继续接收用户)

非法转移记 warn 不抛（避免线上单条卡死整 Agent）。

桌宠端 (DataChannel mirror) 拿到状态可以亮 5 色灯：
    idle: 灰 / listening: 绿 / thinking: 黄 / speaking: 蓝 / interrupted: 红
"""

from __future__ import annotations

import asyncio
import logging
from enum import Enum

logger = logging.getLogger(__name__)


class AgentState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    INTERRUPTED = "interrupted"


_LEGAL: dict[AgentState, set[AgentState]] = {
    AgentState.IDLE:        {AgentState.LISTENING},
    AgentState.LISTENING:   {AgentState.THINKING, AgentState.IDLE},
    AgentState.THINKING:    {AgentState.SPEAKING, AgentState.IDLE},
    AgentState.SPEAKING:    {AgentState.INTERRUPTED, AgentState.IDLE},
    # INTERRUPTED → 理论上应该先回 LISTENING（handler 会这么做），
    # 但 livekit-agents 的 event 顺序可能把 user_speech_committed 直接
    # 打到 INTERRUPTED 上（review fix #73：原只允许 →LISTENING/IDLE 导致
    # 后续 THINKING/SPEAKING 被判非法，状态卡死）
    AgentState.INTERRUPTED: {
        AgentState.LISTENING,
        AgentState.THINKING,
        AgentState.SPEAKING,
        AgentState.IDLE,
    },
}


class AgentStateMachine:
    """单 Room 单 Agent 一份；await transition() 通知订阅者切灯/计时器复位"""

    def __init__(self) -> None:
        self._state: AgentState = AgentState.IDLE
        self._lock = asyncio.Lock()
        self._observers: list = []  # async callable[[old, new], None]

    @property
    def state(self) -> AgentState:
        return self._state

    def subscribe(self, observer) -> None:
        """observer(old: AgentState, new: AgentState) — 异步函数"""
        self._observers.append(observer)

    async def transition(self, new: AgentState) -> bool:
        async with self._lock:
            old = self._state
            if new == old:
                return True
            if new not in _LEGAL.get(old, set()):
                logger.warning("非法状态转移 %s → %s（忽略）", old.value, new.value)
                return False
            self._state = new

        # 解锁后再 fire observers，避免 observer 回调期间死锁
        for ob in self._observers:
            try:
                await ob(old, new)
            except Exception:
                logger.exception("AgentStateMachine observer 异常 old=%s new=%s", old, new)
        return True
