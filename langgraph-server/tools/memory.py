"""记忆域工具 — 画像读取（直查本地 PG）"""

import json
import logging

from db_pool import get_pool
from tools.registry import register_tool

logger = logging.getLogger(__name__)


@register_tool(
    "memory.get",
    description="获取用户画像和偏好事实",
    required_args=["user_id"],
    optional_args=["category"],
)
async def memory_get(args: dict, client) -> dict:
    """从 memory_facts + memory_profiles 直接读取，不依赖 mock-api"""
    paper_id = args.get("user_id") or args.get("paper_id", "")
    category = args.get("category")

    if not paper_id:
        return {"error": "user_id 不能为空"}

    pool = await get_pool()
    async with pool.acquire() as conn:
        # 画像
        profile_row = await conn.fetchrow(
            "SELECT local_profile, global_profile, generated_at FROM memory_profiles WHERE user_id = $1",
            paper_id,
        )

        # 事实（未过期的）
        if category:
            fact_rows = await conn.fetch(
                """SELECT category, key, value, value_type, confidence, source, updated_at
                   FROM memory_facts
                   WHERE user_id = $1 AND category = $2
                     AND (expired_at IS NULL OR expired_at > NOW())
                   ORDER BY category, updated_at DESC""",
                paper_id, category,
            )
        else:
            fact_rows = await conn.fetch(
                """SELECT category, key, value, value_type, confidence, source, updated_at
                   FROM memory_facts
                   WHERE user_id = $1
                     AND (expired_at IS NULL OR expired_at > NOW())
                   ORDER BY category, updated_at DESC""",
                paper_id,
            )

    # 组装结果
    facts_by_category: dict[str, list] = {}
    for r in fact_rows:
        cat = r["category"]
        val = r["value"]
        if r["value_type"] == "array":
            try:
                val = json.loads(val)
            except (json.JSONDecodeError, TypeError):
                pass
        facts_by_category.setdefault(cat, []).append({
            "key": r["key"],
            "value": val,
            "confidence": round(r["confidence"], 2),
            "source": r["source"],
        })

    return {
        "user_id": paper_id,
        "profile": profile_row["local_profile"] if profile_row else None,
        "facts": facts_by_category,
        "facts_count": len(fact_rows),
    }
