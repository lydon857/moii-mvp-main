from __future__ import annotations

import hashlib
from typing import Any


class DedupQueryError(Exception):
    """dedup 查询失败 —— 调用方 fail-closed skip 此店此规则（N4）。"""


def dedup_key_hash(dedup_key: str) -> str:
    return hashlib.sha256(dedup_key.encode("utf-8")).hexdigest()


async def seen(conn: Any, store_id: str, dedup_key: str) -> bool:
    """N4：唯一真相源 = events 表。WHERE 含 pending+sent —— crash-pending 行算"已存在"，
    续推唯一交给 recovery_tick。查询失败 fail-closed。"""
    h = dedup_key_hash(dedup_key)
    try:
        row = await conn.fetchrow(
            "SELECT 1 FROM bot8p_alert_events "
            "WHERE store_id = $1 AND dedup_key_hash = $2 "
            "  AND push_status IN ('pending', 'sent') LIMIT 1",
            store_id, h,
        )
    except Exception as e:
        raise DedupQueryError(str(e)) from e
    return row is not None
