"""
LLM Provider 熔断器
- 连续失败 N 次 → 标记 unhealthy,get_llm() 跳过
- unhealthy 后 TTL 秒 → 半开状态,允许一次试探
- 试探成功 → 恢复 closed;失败 → 重置 TTL
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from threading import Lock

logger = logging.getLogger(__name__)

FAIL_THRESHOLD = 3       # 连续失败多少次熔断
COOLDOWN_SEC = 30.0      # unhealthy 持续时间


@dataclass
class _State:
    fail_count: int = 0
    opened_at: float = 0.0   # 0 = closed
    half_open_inflight: bool = False


_states: dict[str, _State] = {}
_lock = Lock()


def _get(provider: str) -> _State:
    st = _states.get(provider)
    if st is None:
        st = _State()
        _states[provider] = st
    return st


def is_available(provider: str) -> bool:
    """返回该 provider 当前是否可用(closed 或 half-open)"""
    with _lock:
        st = _get(provider)
        if st.opened_at == 0:
            return True
        if time.monotonic() - st.opened_at >= COOLDOWN_SEC:
            # 半开:允许一次试探
            if not st.half_open_inflight:
                st.half_open_inflight = True
                logger.info(f"🔌 熔断器 {provider} 半开,允许一次试探")
                return True
            return False
        return False


def record_success(provider: str) -> None:
    with _lock:
        st = _get(provider)
        if st.opened_at != 0:
            logger.info(f"✅ 熔断器 {provider} 恢复 closed")
        st.fail_count = 0
        st.opened_at = 0.0
        st.half_open_inflight = False


def record_failure(provider: str) -> None:
    with _lock:
        st = _get(provider)
        st.fail_count += 1
        st.half_open_inflight = False
        if st.opened_at != 0:
            # 半开试探失败 → 重置 cooldown
            st.opened_at = time.monotonic()
            logger.warning(f"⚠️ 熔断器 {provider} 半开试探失败,重置 cooldown {COOLDOWN_SEC}s")
        elif st.fail_count >= FAIL_THRESHOLD:
            st.opened_at = time.monotonic()
            logger.warning(f"🚫 熔断器 {provider} 打开(连续失败 {st.fail_count} 次),冷却 {COOLDOWN_SEC}s")


def snapshot() -> dict[str, dict]:
    """调试用:返回所有 provider 状态"""
    with _lock:
        now = time.monotonic()
        return {
            p: {
                "state": "closed" if st.opened_at == 0 else ("half_open" if now - st.opened_at >= COOLDOWN_SEC else "open"),
                "fail_count": st.fail_count,
                "opened_sec_ago": round(now - st.opened_at, 1) if st.opened_at else 0,
            }
            for p, st in _states.items()
        }
