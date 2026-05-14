"""
意图关键词缓存 — Redis Hash + 内存镜像

Redis Key: router:kw_cache  (Hash: keyword → intent)
Redis Key: router:kw_ts     (Hash: keyword → unix_timestamp)

启动时从 Redis 加载到内存，运行时双写（内存 + Redis），保证：
- 读取零延迟（纯内存 dict 查找）
- 持久化（Redis 存储，重启不丢失）
- TTL 淘汰（30 天未使用的关键词自动清理）
"""

from __future__ import annotations

import logging
import os
import time

_logger = logging.getLogger(__name__)

# ── 配置常量 ──
_APP_NAME = os.getenv("APP", "moii")
_REDIS_KW_KEY = f"{_APP_NAME}:router:kw_cache"   # Hash: keyword → intent
_REDIS_TS_KEY = f"{_APP_NAME}:router:kw_ts"       # Hash: keyword → timestamp(str)
_MAX_ENTRIES = 2000                    # 最大缓存条数
_TTL_SECONDS = 30 * 24 * 3600         # 30 天

# ── 内存镜像 ──
_mem_cache: dict[str, str] = {}       # keyword → intent
_mem_ts: dict[str, float] = {}        # keyword → timestamp
_loaded = False


async def load_from_redis() -> int:
    """启动时从 Redis 加载全量缓存到内存，返回加载条数"""
    global _loaded
    from core.redis_client import get_redis

    try:
        r = await get_redis()
        kw_map = await r.hgetall(_REDIS_KW_KEY)
        ts_map = await r.hgetall(_REDIS_TS_KEY)

        now = time.time()
        expired = []
        for kw, intent in kw_map.items():
            ts = float(ts_map.get(kw, "0"))
            if now - ts > _TTL_SECONDS:
                expired.append(kw)
            else:
                _mem_cache[kw] = intent
                _mem_ts[kw] = ts

        # 清理过期条目
        if expired:
            await r.hdel(_REDIS_KW_KEY, *expired)
            await r.hdel(_REDIS_TS_KEY, *expired)
            _logger.info("清理 %d 条过期关键词缓存", len(expired))

        _loaded = True
        _logger.info("从 Redis 加载 %d 条关键词缓存", len(_mem_cache))
        return len(_mem_cache)

    except Exception:
        _logger.warning("Redis 加载关键词缓存失败，使用空缓存启动", exc_info=True)
        _loaded = True
        return 0


def lookup(text: str) -> str | None:
    """在内存缓存中查找：text 包含某个已缓存关键词 → 返回 intent，否则 None。
    按关键词长度降序匹配，优先长词。"""
    if not _mem_cache:
        return None
    # 按长度降序遍历，避免短词误匹配
    for kw in sorted(_mem_cache, key=len, reverse=True):
        if kw in text:
            return _mem_cache[kw]
    return None


async def learn(keywords: list[str], intent: str) -> None:
    """LLM 返回新关键词时，双写到内存 + Redis"""
    if not keywords or not intent:
        return

    from core.redis_client import get_redis
    now = time.time()
    ts_str = str(now)

    # 容量控制：超限时淘汰最旧的
    if len(_mem_cache) + len(keywords) > _MAX_ENTRIES:
        await _evict(len(keywords))

    try:
        r = await get_redis()
        pipe = r.pipeline()
        for kw in keywords:
            kw = kw.strip()
            if not kw or len(kw) < 2:
                continue
            _mem_cache[kw] = intent
            _mem_ts[kw] = now
            pipe.hset(_REDIS_KW_KEY, kw, intent)
            pipe.hset(_REDIS_TS_KEY, kw, ts_str)
        await pipe.execute()
    except Exception:
        # Redis 写失败不影响内存缓存
        _logger.warning("Redis 写入关键词缓存失败", exc_info=True)


async def _evict(need: int) -> None:
    """淘汰最旧的 need 条记录"""
    if not _mem_ts:
        return
    oldest = sorted(_mem_ts, key=lambda k: _mem_ts[k])[:need]

    for kw in oldest:
        _mem_cache.pop(kw, None)
        _mem_ts.pop(kw, None)

    try:
        from core.redis_client import get_redis
        r = await get_redis()
        if oldest:
            await r.hdel(_REDIS_KW_KEY, *oldest)
            await r.hdel(_REDIS_TS_KEY, *oldest)
    except Exception:
        _logger.warning("Redis 淘汰关键词缓存失败", exc_info=True)


def cache_size() -> int:
    """当前缓存条数"""
    return len(_mem_cache)
