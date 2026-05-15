"""care 进程级状态字典（运维诊断用）。

handle_session 协程在关键节点更新进程级 dict；inspect 端点读字典 dump 现状。
**不进 Redis**——纯内存，重启清零。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field, asdict
from typing import Optional


_LAST_ERRORS_CAP = 5   # last_errors ring buffer 容量


@dataclass
class SessionInfo:
    client_id: str
    paper_id: Optional[str] = None
    area_name: Optional[str] = None
    session_started_at: int = field(default_factory=lambda: int(time.time()))
    last_pushed_balance: Optional[float] = None
    next_check_at_estimate: Optional[int] = None    # 下次复查的预计时刻
    last_observed_balance: Optional[float] = None
    last_observed_at: Optional[int] = None
    # P2#9 ring buffer：保留最近 N 条 (timestamp, msg)，便于多步退出时排查
    last_errors: list[tuple[int, str]] = field(default_factory=list)
    task: Optional[asyncio.Task] = field(default=None, repr=False, compare=False)


# client_id → SessionInfo
_active: dict[str, SessionInfo] = {}


def register(client_id: str, task: asyncio.Task) -> SessionInfo:
    """注册并返回 handle（SessionInfo 实例）。

    返回的 handle **必须** 在 unregister 时传回，以避免 client_id 重连竞态：
    旧连接的 finally 不会误删新连接已覆盖的注册项。
    """
    info = SessionInfo(client_id=client_id, task=task)
    _active[client_id] = info
    return info


def unregister(handle: SessionInfo) -> None:
    """凭 handle 比对再删 —— 仅当 _active[client_id] 仍是同一个 handle 时才删。

    应对场景：同 client_id 短时间重连导致 _active[cid] 被新 handle 覆盖；
    旧连接 finally 时若按 client_id 盲删，会把新连接也清掉。
    """
    cur = _active.get(handle.client_id)
    if cur is handle:
        _active.pop(handle.client_id, None)


def get(client_id: str) -> Optional[SessionInfo]:
    return _active.get(client_id)


def update(client_id: str, **kwargs) -> None:
    info = _active.get(client_id)
    if info is None:
        return
    for k, v in kwargs.items():
        if hasattr(info, k):
            setattr(info, k, v)


def append_last_error(client_id: str, msg: str, *, _now: Optional[int] = None) -> None:
    """追加错误到 last_errors ring buffer，最多 _LAST_ERRORS_CAP 条。

    handler 在多步退出场景下（例如 step1 fail 想 retry → step2 又 fail）
    可以保留链路全貌，而不是只能看最后一条。
    """
    info = _active.get(client_id)
    if info is None:
        return
    ts = _now if _now is not None else int(time.time())
    info.last_errors.append((ts, msg))
    if len(info.last_errors) > _LAST_ERRORS_CAP:
        del info.last_errors[0:len(info.last_errors) - _LAST_ERRORS_CAP]


def snapshot(client_id: str) -> Optional[dict]:
    info = _active.get(client_id)
    if info is None:
        return None
    # 手动构造（asdict 会 deepcopy Task 而 Task 不可 pickle）
    last_errors_view = [{"at": ts, "msg": m} for ts, m in info.last_errors]
    return {
        "client_id": info.client_id,
        "paper_id": info.paper_id,
        "area_name": info.area_name,
        "session_started_at": info.session_started_at,
        "last_pushed_balance": info.last_pushed_balance,
        "next_check_at_estimate": info.next_check_at_estimate,
        "last_observed_balance": info.last_observed_balance,
        "last_observed_at": info.last_observed_at,
        # 保留 last_error 兼容字段：取 ring buffer 末尾
        "last_error": info.last_errors[-1][1] if info.last_errors else None,
        "last_errors": last_errors_view,
        "connected": info.task is not None and not info.task.done(),
    }


def active_count() -> int:
    return len(_active)
