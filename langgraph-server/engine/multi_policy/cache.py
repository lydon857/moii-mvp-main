"""policy_id Redis 缓存（24h TTL）— 给 selector 在平局场景做 tie-break 用，避免 cold-start 漂移。

key 格式：mp:policy:{paper_id}:{question_hash}
val：policy_id 字符串
TTL：24h（让 profile 演化 + #426 反向训练后续负反馈有自然窗口反映到下一轮决策）
"""

from __future__ import annotations

import logging

from core.redis_client import get_redis

logger = logging.getLogger(__name__)

POLICY_TTL_SECONDS = 24 * 3600


def _key(paper_id: str, question_hash: str) -> str:
    return f"mp:policy:{paper_id}:{question_hash}"


async def get_cached_policy(paper_id: str, question_hash: str) -> str | None:
    """缺 paper_id / 空 hash / Redis 异常 → 全部 None（让上游走新选）。"""
    if not paper_id or not question_hash:
        return None
    try:
        client = await get_redis()
        raw = await client.get(_key(paper_id, question_hash))
    except Exception as e:
        logger.warning("multi_policy cache get failed: %s", e)
        return None
    if raw is None:
        return None
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="ignore")
    return str(raw)


async def set_cached_policy(paper_id: str, question_hash: str, policy_id: str) -> bool:
    if not paper_id or not question_hash or not policy_id:
        return False
    try:
        client = await get_redis()
        await client.set(_key(paper_id, question_hash), policy_id, ex=POLICY_TTL_SECONDS)
        return True
    except Exception as e:
        logger.warning("multi_policy cache set failed: %s", e)
        return False


