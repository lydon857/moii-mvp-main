"""
画像生成器 — 定期将 memory_facts 压缩为自然语言画像

触发条件：facts 变更超 5 条或距上次生成超 7 天
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from core.db_pool import get_pool

logger = logging.getLogger(__name__)

PROFILE_MAX_LENGTH = 150  # 画像最大字数
FACT_CHANGE_THRESHOLD = 5  # facts 变更超过此数触发重新生成
PROFILE_STALE_DAYS = 7     # 超过此天数未更新则重新生成


async def generate_profiles_batch() -> int:
    """扫描需要更新画像的用户，批量生成。返回生成数量。"""
    pool = await get_pool()
    async with pool.acquire() as conn:
        # 找出需要更新画像的用户：
        # 1. 有 facts 但没画像
        # 2. facts 数量比画像快照时多 ≥ FACT_CHANGE_THRESHOLD
        # 3. 画像超过 PROFILE_STALE_DAYS 天未更新
        cutoff = datetime.now(tz=timezone.utc) - timedelta(days=PROFILE_STALE_DAYS)
        rows = await conn.fetch("""
            WITH paper_facts AS (
                SELECT paper_id, COUNT(*) AS cnt
                FROM memory_facts
                WHERE expired_at IS NULL OR expired_at > NOW()
                GROUP BY paper_id
            )
            SELECT pf.paper_id, pf.cnt AS fact_count,
                   mp.fact_count AS profile_fact_count,
                   mp.generated_at
            FROM paper_facts pf
            LEFT JOIN memory_profiles mp ON pf.paper_id = mp.paper_id
            WHERE mp.paper_id IS NULL                                   -- 没画像
               OR (pf.cnt - COALESCE(mp.fact_count, 0)) >= $1           -- facts 变化多
               OR mp.generated_at < $2                                   -- 画像过期
            LIMIT 50
        """, FACT_CHANGE_THRESHOLD, cutoff)

    count = 0
    for row in rows:
        try:
            await _generate_one(row["paper_id"])
            count += 1
        except Exception:
            logger.warning("generate_profile 失败: paper_id=%s", row["paper_id"], exc_info=True)

    if count:
        logger.info("画像生成完成: %d 个用户", count)
    return count


async def _generate_one(paper_id: str) -> None:
    """为一个 paper_id 生成画像"""
    pool = await get_pool()
    async with pool.acquire() as conn:
        facts = await conn.fetch("""
            SELECT category, key, value, value_type, confidence
            FROM memory_facts
            WHERE paper_id = $1 AND (expired_at IS NULL OR expired_at > NOW())
            ORDER BY confidence DESC, updated_at DESC
        """, paper_id)

    if not facts:
        return

    # 构造 facts 文本给 LLM
    fact_lines = []
    for f in facts:
        val = f["value"]
        if f["value_type"] == "array":
            try:
                val = "、".join(json.loads(val))
            except (json.JSONDecodeError, TypeError):
                pass
        fact_lines.append(f"[{f['category']}] {f['key']}: {val} (置信度{f['confidence']:.1f})")

    facts_text = "\n".join(fact_lines)

    # LLM 压缩
    prompt = (
        f"根据以下用户事实，生成一段不超过{PROFILE_MAX_LENGTH}字的用户画像摘要。\n"
        f"用第三人称，口语化，突出对服务有帮助的**抽象**偏好（如：口味偏甜/偏辣、喜欢夜间活动、独自或结伴、消费档位、游戏风格）。\n"
        f"硬规则——避免幻觉：\n"
        f"1. **禁止列举具体商品名、品牌名、SKU**（如'可乐/雪碧/薯片/原神/CS2'等具体词），它们不是权威事实，会诱导下游 LLM 编造价格和规格。\n"
        f"2. 只描述抽象偏好（爱喝碳酸类、爱吃咸味零食、喜欢 MOBA 类游戏），让下游 LLM 自己查工具获取真实 SKU。\n"
        f"3. 不要提具体价格、型号、数量。\n\n"
        f"事实列表：\n{facts_text}\n\n"
        f"画像摘要："
    )

    try:
        from core.llm import get_llm
        llm = await get_llm()
        result = await llm.ainvoke([{"role": "user", "content": prompt}])
        profile_text = result.content.strip()
        # 截断
        if len(profile_text) > PROFILE_MAX_LENGTH:
            profile_text = profile_text[:PROFILE_MAX_LENGTH]
    except Exception:
        # LLM 不可用时用简单拼接兜底
        logger.warning("LLM 画像生成失败，使用拼接兜底", exc_info=True)
        profile_text = _fallback_profile(facts)

    # 写入 memory_profiles
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO memory_profiles (paper_id, local_profile, fact_count, generated_at)
            VALUES ($1, $2, $3, NOW())
            ON CONFLICT (paper_id) DO UPDATE SET
                local_profile = $2,
                fact_count = $3,
                generated_at = NOW(),
                sync_version = memory_profiles.sync_version + 1
        """, paper_id, profile_text, len(facts))

    logger.info("画像生成: paper_id=%s len=%d facts=%d", paper_id, len(profile_text), len(facts))


def _fallback_profile(facts) -> str:
    """LLM 不可用时的简单拼接兜底"""
    parts = []
    for f in facts[:8]:
        val = f["value"]
        if f["value_type"] == "array":
            try:
                val = "、".join(json.loads(val))
            except (json.JSONDecodeError, TypeError):
                pass
        parts.append(f"{f['key']}: {val}")
    return "；".join(parts)
