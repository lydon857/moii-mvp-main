"""L1 / C7：app-agnostic 周期任务注册器（asyncio，不引 APScheduler/celery，N1/S1）。

禁 import apps/*（import-linter 守）。不内置任何 alert/bot8p 概念——PeriodicTask 由 L3 构造后 register。
"""
from __future__ import annotations

import asyncio
import contextlib
import random
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

IncidentCb = Callable[[str, int], None]


@dataclass(frozen=True)
class PeriodicTask:
    name: str
    fn: Callable[[], Awaitable[None]]
    interval_s: float
    jitter_s: float = 0.0
    initial_delay_s: float = 0.0
    max_consecutive_failures: int = 5


class Scheduler:
    def __init__(self, on_incident: Optional[IncidentCb] = None) -> None:
        self._tasks: dict[str, PeriodicTask] = {}
        self._running: list[asyncio.Task[None]] = []
        self._stopping = False
        self._on_incident = on_incident

    def register(self, task: PeriodicTask) -> None:
        if task.name in self._tasks:
            raise ValueError(f"duplicate task: {task.name}")
        self._tasks[task.name] = task

    async def start(self) -> None:
        self._stopping = False
        self._running = [asyncio.create_task(self._loop(t)) for t in self._tasks.values()]

    async def stop(self, timeout_s: float = 10.0) -> None:
        self._stopping = True
        for t in self._running:
            t.cancel()
        if self._running:
            # gather 吞每个任务的 CancelledError/异常，确认真正结束后再清空（架构/eng/sec review）
            await asyncio.gather(
                *(self._await_with_timeout(t, timeout_s) for t in self._running),
                return_exceptions=True,
            )
        # 仅清掉确认 done 的；未 done 的保留以便 is_stopped() 如实反映（不假装已停）
        self._running = [t for t in self._running if not t.done()]

    async def _await_with_timeout(self, task: "asyncio.Task[None]", timeout_s: float) -> None:
        with contextlib.suppress(asyncio.CancelledError, asyncio.TimeoutError):
            await asyncio.wait_for(task, timeout=timeout_s)

    def is_stopped(self) -> bool:
        # 真实完成态：已请求停 且 无残留未完成任务（不靠标志位假装）
        return self._stopping and all(t.done() for t in self._running)

    async def run_once(self, name: str) -> None:
        await self._tasks[name].fn()

    async def _loop(self, task: PeriodicTask) -> None:
        if task.initial_delay_s:
            await asyncio.sleep(task.initial_delay_s)
        failures = 0
        while not self._stopping:
            try:
                await task.fn()
                failures = 0
            except asyncio.CancelledError:
                raise
            except Exception:  # 单 tick 失败永不杀循环（S6）
                # 安全：禁 logger.exception(raw)/记录异常文本 —— repr 可能含凭据/上游明文。
                # 只上报 (name, count)，由 on_incident 决定脱敏后的告警动作。
                failures += 1
                if failures >= task.max_consecutive_failures and self._on_incident:
                    self._on_incident(task.name, failures)
            jitter = random.uniform(-task.jitter_s, task.jitter_s) if task.jitter_s else 0.0
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.sleep(max(0.0, task.interval_s + jitter))
