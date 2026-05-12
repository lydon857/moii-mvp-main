"""W4 F3 (#96) — Guidance / LiveKit observability

W4 不依赖 prometheus_client（少一个 dep）；用进程内 Counter / Histogram，
通过 GET /v1/_metrics（A1 wire-up PR 加端点）输出 JSON 给 admin 看。
真正接 Prometheus 是 W5+ 的事，这里把语义先落地。

6 指标（task #96 描述）：
- guidance_session_started{fault_id}    Counter
- guidance_session_resolved{fault_id}   Counter
- guidance_session_escalated{fault_id}  Counter
- guidance_session_timeout{fault_id}    Counter
- guidance_step_avg_duration_sec{fault_id, step_id}  Histogram (mean only)
- livekit_session_duration_sec{room_id}              Histogram (mean only)
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from threading import RLock

logger = logging.getLogger(__name__)


class _Counter:
    __slots__ = ("_data", "_lock")

    def __init__(self) -> None:
        self._data: dict[tuple, int] = defaultdict(int)
        self._lock = RLock()

    def inc(self, **labels) -> None:
        key = tuple(sorted(labels.items()))
        with self._lock:
            self._data[key] += 1

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [
                {"labels": dict(k), "value": v}
                for k, v in sorted(self._data.items())
            ]

    def reset(self) -> None:
        with self._lock:
            self._data.clear()


class _Histogram:
    """简化版 — 只保留 count + sum，给 admin 算 mean；不存桶（W4 够用）。"""
    __slots__ = ("_count", "_sum", "_lock")

    def __init__(self) -> None:
        self._count: dict[tuple, int] = defaultdict(int)
        self._sum: dict[tuple, float] = defaultdict(float)
        self._lock = RLock()

    def observe(self, value: float, **labels) -> None:
        key = tuple(sorted(labels.items()))
        with self._lock:
            self._count[key] += 1
            self._sum[key] += float(value)

    def snapshot(self) -> list[dict]:
        with self._lock:
            out = []
            for key in sorted(set(self._count) | set(self._sum)):
                cnt = self._count.get(key, 0)
                total = self._sum.get(key, 0.0)
                mean = total / cnt if cnt else 0.0
                out.append({
                    "labels": dict(key),
                    "count": cnt,
                    "sum": total,
                    "mean": mean,
                })
            return out

    def reset(self) -> None:
        with self._lock:
            self._count.clear()
            self._sum.clear()


# ── 6 个全局指标 ────────────────────────────────────

session_started = _Counter()
session_resolved = _Counter()
session_escalated = _Counter()
session_timeout = _Counter()
step_duration = _Histogram()
livekit_session_duration = _Histogram()


def record_session_started(fault_id: str) -> None:
    session_started.inc(fault_id=fault_id or "unknown")


def record_session_resolved(fault_id: str) -> None:
    session_resolved.inc(fault_id=fault_id or "unknown")


def record_session_escalated(fault_id: str) -> None:
    session_escalated.inc(fault_id=fault_id or "unknown")


def record_session_timeout(fault_id: str) -> None:
    session_timeout.inc(fault_id=fault_id or "unknown")


def record_step_duration(fault_id: str, step_id: str, duration_sec: float) -> None:
    if duration_sec < 0:
        return
    step_duration.observe(
        duration_sec,
        fault_id=fault_id or "unknown",
        step_id=step_id or "unknown",
    )


def record_livekit_session_duration(room_id: str, duration_sec: float) -> None:
    """room_id 是高基数标签（每个 session 唯一），Prometheus 等外部系统会被打爆
    → 这里从一开始就不带 label 入 histogram。room_id 只做日志追踪用。
    （全局 mean/count 足够看 W4 语音对话时长分布；需要单 session 追踪查日志即可）
    """
    if duration_sec < 0:
        return
    logger.debug("livekit_session_duration room_id=%s duration=%.2fs", room_id, duration_sec)
    livekit_session_duration.observe(duration_sec)


def snapshot_all() -> dict:
    """汇总 6 指标当前值（admin /v1/_metrics 用）"""
    return {
        "guidance_session_started": session_started.snapshot(),
        "guidance_session_resolved": session_resolved.snapshot(),
        "guidance_session_escalated": session_escalated.snapshot(),
        "guidance_session_timeout": session_timeout.snapshot(),
        "guidance_step_duration_sec": step_duration.snapshot(),
        "livekit_session_duration_sec": livekit_session_duration.snapshot(),
        "snapshot_at": int(time.time()),
    }


def reset_all() -> None:
    """测试隔离用"""
    for m in (
        session_started, session_resolved, session_escalated, session_timeout,
        step_duration, livekit_session_duration,
    ):
        m.reset()
