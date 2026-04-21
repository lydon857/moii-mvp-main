"""memory_profiles → 平台同步（W4+ 实现）

字段预留：memory_profiles 已在 _ensure_memory_tables 加
    synced_to_platform / synced_at / sync_error
三列。W3 本文件只保留 no-op 壳。
"""

from __future__ import annotations

import logging

from core.config import PLATFORM_SYNC_ENABLED

logger = logging.getLogger(__name__)


async def sync_profile_batch(limit: int | None = None) -> dict:
    """推送未同步的 memory_profiles 到平台。

    W3：PLATFORM_SYNC_ENABLED=false 时 no-op。
    W4+：SELECT → PlatformSyncClient.post_batch("profile", ...) → 回填 synced_* 列。
    """
    if not PLATFORM_SYNC_ENABLED:
        logger.debug("platform_sync disabled, skipping profile batch")
        return {"skipped": True, "reason": "disabled"}

    raise NotImplementedError("platform sync for memory_profiles not implemented yet")
