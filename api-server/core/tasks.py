"""共享后台 task 跟踪器 — lifespan shutdown 时统一 cancel + drain。

避免裸 `task.cancel()` 不 await 留下的 race（pool 已关、conn 还在用），
也避免 `_pending_tasks` 这种全局 set 在每个 app 各 copy 一份。
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

logger = logging.getLogger(__name__)


class TaskTracker:
    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()

    def spawn(self, coro: Coroutine[Any, Any, Any]) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def drain(self, timeout: float = 5.0) -> None:
        """cancel 所有在途 task 并带超时等其退出，避免阻塞 lifespan shutdown。"""
        if not self._tasks:
            return
        pending = list(self._tasks)
        for t in pending:
            t.cancel()
        try:
            await asyncio.wait_for(
                asyncio.gather(*pending, return_exceptions=True),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "TaskTracker.drain: %d 个后台 task 未在 %.1fs 内退出",
                len(pending), timeout,
            )
