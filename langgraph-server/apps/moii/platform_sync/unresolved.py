"""unresolved_questions → 平台同步（W3 预留，W4+ 真实实现）"""

from __future__ import annotations

import logging

from core.config import PLATFORM_SYNC_BATCH_SIZE, PLATFORM_SYNC_ENABLED

logger = logging.getLogger(__name__)


async def sync_unresolved_batch(limit: int | None = None) -> dict:
    """查 synced_to_platform=false 的记录，批量推平台。

    W3：PLATFORM_SYNC_ENABLED=false 时 no-op，只 debug log。
    W4+：实现
        1) SELECT ... WHERE synced_to_platform = false LIMIT $1
        2) 按 site_id 分组，PlatformSyncClient.post_batch("unresolved", ...)
        3) 成功的 UPDATE synced_to_platform=true, synced_at=NOW()
        4) 失败的 UPDATE sync_error=$err，下次重试
    """
    if not PLATFORM_SYNC_ENABLED:
        logger.debug("platform_sync disabled, skipping unresolved batch")
        return {"skipped": True, "reason": "disabled"}

    # TODO(W4+): 实现真同步
    raise NotImplementedError("platform sync for unresolved_questions not implemented yet")
