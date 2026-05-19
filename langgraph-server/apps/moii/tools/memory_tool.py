"""记忆域工具 — 画像读取（直查本地 PG）"""

import json
import logging

from core.db_pool import get_pool
from engine.tool_registry import register_tool

logger = logging.getLogger(__name__)


# site_id 隔离 SQL 片段（PR #128 codex 复审 P1 fix）—— local scope facts 按 site 隔离
#
# 行为：
# - scope != 'local'：always 命中（跨店共享，syncable facts）
# - scope == 'local' AND origin_site_id IS NULL：legacy 数据兜底命中（pre-#128 行）
# - scope == 'local' AND origin_site_id = current_site：命中
# - scope == 'local' AND origin_site_id != current_site：**屏蔽**（跨店泄漏修复点）
_SITE_ISOLATION_WHERE = (
    " AND (scope <> 'local' OR origin_site_id IS NULL OR origin_site_id = "
)


@register_tool(
    "memory.get",
    description="获取用户画像和偏好事实（site_id 传时按 site 隔离 local scope）",
    required_args=["paper_id"],
    optional_args=["category", "site_id"],
)
async def memory_get(args: dict, client) -> dict:
    """从 memory_facts + memory_profiles 直接读取，不依赖 mock-api。

    site_id 可选；传了 → local scope facts 按 site 隔离（防 A 店 preferred_seat
    泄漏到 B 店）。不传 → 兼容老 caller，跳过 site 过滤。
    """
    paper_id = args.get("paper_id", "")
    category = args.get("category")
    site_id = args.get("site_id", "") or ""

    if not paper_id:
        return {"error": "paper_id 不能为空"}

    pool = await get_pool()
    async with pool.acquire() as conn:
        # 画像
        profile_row = await conn.fetchrow(
            "SELECT local_profile, global_profile, generated_at FROM memory_profiles WHERE paper_id = $1",
            paper_id,
        )

        # 事实（未过期 + site_id 隔离 local scope）
        if site_id:
            if category:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence, source, updated_at
                       FROM memory_facts
                       WHERE paper_id = $1 AND category = $2
                         AND (expired_at IS NULL OR expired_at > NOW())
                         AND (scope <> 'local' OR origin_site_id IS NULL OR origin_site_id = $3)
                       ORDER BY category, updated_at DESC""",
                    paper_id, category, site_id,
                )
            else:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence, source, updated_at
                       FROM memory_facts
                       WHERE paper_id = $1
                         AND (expired_at IS NULL OR expired_at > NOW())
                         AND (scope <> 'local' OR origin_site_id IS NULL OR origin_site_id = $2)
                       ORDER BY category, updated_at DESC""",
                    paper_id, site_id,
                )
        else:
            if category:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence, source, updated_at
                       FROM memory_facts
                       WHERE paper_id = $1 AND category = $2
                         AND (expired_at IS NULL OR expired_at > NOW())
                       ORDER BY category, updated_at DESC""",
                    paper_id, category,
                )
            else:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence, source, updated_at
                       FROM memory_facts
                       WHERE paper_id = $1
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
        "paper_id": paper_id,
        "profile": profile_row["local_profile"] if profile_row else None,
        "facts": facts_by_category,
        "facts_count": len(fact_rows),
    }


@register_tool(
    "memory.get_facts",
    description="结构化直读用户画像事实（返 flat dict）；site_id 传时按 site 隔离 local scope",
    required_args=["paper_id"],
    optional_args=["category", "keys", "site_id"],
)
async def memory_get_facts(args: dict, client) -> dict:
    """[D1] 跟 memory.get 互补：返 flat dict {category: {key: value}}，dispatcher/food/dispatcher_greeting 直读不用 walk list。

    可选过滤：
    - category: 只返某 category（如 "demographics" / "food" / "game"）
    - keys: 只返指定 key 列表（跨 category，如 ["sex", "favorite_drinks"]）
    - site_id: PR #128 codex 复审 P1 — local scope facts 按 site 隔离；不传跳过过滤
    """
    paper_id = args.get("paper_id", "")
    if not paper_id:
        return {"error": "paper_id 不能为空"}

    category = args.get("category")
    keys = args.get("keys")  # list[str] | None
    site_id = args.get("site_id", "") or ""

    pool = await get_pool()
    async with pool.acquire() as conn:
        # 用 ANY($1) 接收 list，比拼接 IN clause 安全且简单
        # site_id 传了 → 加 local scope 隔离 WHERE；不传 → 旧行为
        if keys:
            if site_id:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence
                       FROM memory_facts
                       WHERE paper_id = $1 AND key = ANY($2)
                         AND (expired_at IS NULL OR expired_at > NOW())
                         AND (scope <> 'local' OR origin_site_id IS NULL OR origin_site_id = $3)
                       ORDER BY category, updated_at DESC""",
                    paper_id, keys, site_id,
                )
            else:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence
                       FROM memory_facts
                       WHERE paper_id = $1 AND key = ANY($2)
                         AND (expired_at IS NULL OR expired_at > NOW())
                       ORDER BY category, updated_at DESC""",
                    paper_id, keys,
                )
        elif category:
            if site_id:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence
                       FROM memory_facts
                       WHERE paper_id = $1 AND category = $2
                         AND (expired_at IS NULL OR expired_at > NOW())
                         AND (scope <> 'local' OR origin_site_id IS NULL OR origin_site_id = $3)
                       ORDER BY updated_at DESC""",
                    paper_id, category, site_id,
                )
            else:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence
                       FROM memory_facts
                       WHERE paper_id = $1 AND category = $2
                         AND (expired_at IS NULL OR expired_at > NOW())
                       ORDER BY updated_at DESC""",
                    paper_id, category,
                )
        else:
            if site_id:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence
                       FROM memory_facts
                       WHERE paper_id = $1
                         AND (expired_at IS NULL OR expired_at > NOW())
                         AND (scope <> 'local' OR origin_site_id IS NULL OR origin_site_id = $2)
                       ORDER BY category, updated_at DESC""",
                    paper_id, site_id,
                )
            else:
                fact_rows = await conn.fetch(
                    """SELECT category, key, value, value_type, confidence
                       FROM memory_facts
                       WHERE paper_id = $1
                         AND (expired_at IS NULL OR expired_at > NOW())
                       ORDER BY category, updated_at DESC""",
                    paper_id,
                )

    # 同 key 多条按 confidence 最高 / updated_at 最新（SQL 已按 updated_at DESC 排）→ setdefault 只取首条
    facts_flat: dict[str, dict] = {}
    for r in fact_rows:
        cat = r["category"]
        key = r["key"]
        val = r["value"]
        if r["value_type"] == "array":
            try:
                val = json.loads(val)
            except (json.JSONDecodeError, TypeError):
                pass
        facts_flat.setdefault(cat, {}).setdefault(key, val)

    return {
        "paper_id": paper_id,
        "facts": facts_flat,
        "facts_count": sum(len(d) for d in facts_flat.values()),
    }
