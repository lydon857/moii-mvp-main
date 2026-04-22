"""轻量内存指标收集器。

业务语义相关的埋点（site_id 缺失、deprecated 接口命中次数），
用内存 counter 保留，通过 /admin/metrics 读取。
"""

from __future__ import annotations

from collections import defaultdict
from threading import Lock

_fallback_counts: dict[str, int] = defaultdict(int)
_lock = Lock()


def inc_missing_site_id(endpoint: str) -> None:
    """site_id 缺失计数。endpoint: chat_messages / mcp_multi_agent / agent_chat"""
    with _lock:
        _fallback_counts[f"missing_site_id:{endpoint}"] += 1


def inc_deprecated_hit(endpoint: str) -> None:
    """deprecated 接口命中计数。"""
    with _lock:
        _fallback_counts[f"deprecated_hit:{endpoint}"] += 1


def snapshot() -> dict[str, int]:
    """返回当前计数器快照。"""
    with _lock:
        return dict(_fallback_counts)
