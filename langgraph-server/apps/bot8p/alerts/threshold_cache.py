from __future__ import annotations

import time
from typing import Any

_TTL_S = 60.0
_cache: dict[tuple[str, str], tuple[float, bool]] = {}  # (store,rule) -> (ts, enabled)


def fresh_enabled(store_id: str, rule_type: str) -> bool:
    """门#2：≤60s 新鲜度的 enabled 值。过期返回 False（保守，宁可漏不可误推）。"""
    hit = _cache.get((store_id, rule_type))
    if hit and (time.monotonic() - hit[0]) <= _TTL_S:
        return hit[1]
    return False


def put(store_id: str, rule_type: str, enabled: bool) -> None:
    _cache[(store_id, rule_type)] = (time.monotonic(), enabled)


def invalidate(store_id: str, rule_type: str) -> None:
    _cache.pop((store_id, rule_type), None)


def load(store_id: str) -> dict[str, Any]:
    """返回该店各 rule_type 的 threshold dict（M2-T2 接 U3；skeleton 抛 NotImplementedError）。"""
    raise NotImplementedError("threshold_cache.load: M2-T2 接 U3")
