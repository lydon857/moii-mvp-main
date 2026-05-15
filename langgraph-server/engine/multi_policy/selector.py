"""policy 选择器 — profile 驱动 + 每次都「二次思考」。

设计原则（来自 5/14 与用户对齐）：
- 真正的「同问异答」是 LLM + user_memory 注入 prompt 已有机制完成的（深层）
- 本模块只负责 **风格 tag 选择层**（浅层），按 profile 信号挑 prompt prefix
- 每次 select 都按当前 profile 重算 weights — 不盲信缓存，避免一次失误被锁死

cache 角色：
- 不是决定权威，只是平局（margin < CONFIDENCE_MARGIN）场景下的 tie-break
- 明确赢家时（margin >= CONFIDENCE_MARGIN）→ 永远用 fresh argmax →
  → 第一次随机猜错能纠正、profile 演化能立即切换
- 接近平局时 → 优先用 cache → 避免 cold-start 同问题答案漂移

#426 反向训练后会扩：memory_facts 结构化字段直读，替代当前的 user_memory 关键词匹配。
"""

from __future__ import annotations

import logging
import random

from engine.multi_policy import cache
from engine.multi_policy.candidates import PolicyCandidate
from engine.multi_policy.same_question import hash_question
from engine.multi_policy.templates import is_valid_policy

logger = logging.getLogger(__name__)


# 当 top1 - top2 weight 差距 >= 此阈值 → 视为"明确赢家"，永远用 fresh argmax
# 小于此值 → 视为"平局"，优先用缓存稳定（cold-start 主要落这条）
CONFIDENCE_MARGIN = 0.05


# user_memory 关键词 → 偏好风格权重 boost
# 老顾客（多次/通宵/常点） → warm；新用户 / 余额低 → professional；急 → concise
_MEMORY_KEYWORD_BOOSTS: list[tuple[tuple[str, ...], str, float]] = [
    (("通宵", "夜场", "overnight"), "warm", 0.30),
    (("常点", "老样子", "常来"), "warm", 0.20),
    (("首次", "新用户", "首充", "余额不足"), "professional", 0.25),
    (("快", "急", "赶时间", "简单"), "concise", 0.20),
]


def _compute_weights(
    candidates: list[PolicyCandidate],
    user_memory: str,
) -> dict[str, float]:
    """base score_hint + memory 关键词加成 → policy_id → weight 映射。"""
    weights: dict[str, float] = {c["policy_id"]: c.get("score_hint", 0.33) for c in candidates}
    if not user_memory:
        return weights
    mem = user_memory.lower()
    for kws, pid, boost in _MEMORY_KEYWORD_BOOSTS:
        if pid not in weights:
            continue
        if any(kw.lower() in mem for kw in kws):
            weights[pid] = weights.get(pid, 0) + boost
    return weights


def _argmax(weights: dict[str, float]) -> str:
    """选最大 weight；并列时随机取一个（避免每次都同一个）。"""
    if not weights:
        return "professional"
    max_w = max(weights.values())
    top = [pid for pid, w in weights.items() if w >= max_w - 1e-9]
    return random.choice(top) if len(top) > 1 else top[0]


def _margin(weights: dict[str, float]) -> float:
    """top1 - top2 差距；只有 1 个候选时返回 1.0（明确赢家）。"""
    if not weights:
        return 0.0
    sorted_vals = sorted(weights.values(), reverse=True)
    if len(sorted_vals) < 2:
        return 1.0
    return sorted_vals[0] - sorted_vals[1]


async def select_policy(
    paper_id: str,
    user_message: str,
    candidates: list[PolicyCandidate],
    user_memory: str = "",
) -> tuple[str, bool]:
    """选 policy_id；返回 (policy_id, used_cache_for_tie)。

    每次调用都按当前 profile 重算 weights（**二次思考**）。
    - 明确赢家（margin >= CONFIDENCE_MARGIN）→ 用 fresh argmax → profile 演化即刻切换
    - 接近平局 → cache 优先避免 cold-start 漂移；无 cache → 随机破并写入
    """
    if not candidates:
        return "professional", False

    pool = [c for c in candidates if is_valid_policy(c["policy_id"])]
    if not pool:
        return candidates[0]["policy_id"], False

    valid_ids = {c["policy_id"] for c in pool}
    weights = _compute_weights(pool, user_memory)
    margin = _margin(weights)

    qhash = hash_question(user_message)
    valid_cached: str | None = None
    if paper_id and qhash:
        cached = await cache.get_cached_policy(paper_id, qhash)
        if cached and cached in valid_ids:
            valid_cached = cached

    if margin >= CONFIDENCE_MARGIN:
        # 明确赢家：永远走 fresh，cache 只是被覆盖
        chosen = _argmax(weights)
    else:
        # 平局：cache 优先稳定；无 cache 则随机破
        chosen = valid_cached if valid_cached else _argmax(weights)

    if paper_id and qhash:
        await cache.set_cached_policy(paper_id, qhash, chosen)

    return chosen, (chosen == valid_cached)
