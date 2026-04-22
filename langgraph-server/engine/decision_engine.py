"""
决策引擎 — 唯一决策源
评分 + 过滤 + 策略组互斥 + 冷却 + 动态TopK + 分级

输入: suggestions(候选) + context(features/profile/intent/session)
输出: approved(审批通过的建议列表，带 level 和 rendered text)
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from cachetools import TTLCache

logger = logging.getLogger("decision")

# ── 策略组（同组只取得分最高的 1 个）──
STRATEGY_GROUPS = {
    "money":         ["recharge", "all_night", "all_night_info", "recharge_promo"],
    "entertainment": ["continue_game", "overnight_game", "kill_time"],
    "consumption":   ["pair_drink", "suggest_favorite"],
}

# ── 场景黑名单（某些意图下禁止某类推荐）──
SCENE_BLACKLIST = {
    "fault": ["money", "consumption"],   # 报修时不谈钱（用户在生气）
    "billing": ["entertainment"],        # 查账单时先不推游戏
}

# ── 冷却时间（秒）──
COOLDOWN_SECONDS = {
    "recharge":         900,    # 15分钟
    "all_night":        1800,   # 30分钟
    "pair_drink":       300,    # 5分钟
    "continue_game":    600,    # 10分钟
    "suggest_favorite": 300,
    "all_night_info":   1800,
    "recharge_promo":   900,
    "overnight_game":   600,
}

# ── 冷却缓存（内存，单实例。技术债：多实例迁 Redis）──
_cooldown_cache = TTLCache(maxsize=10000, ttl=1800)
_master_cooldown_cache = TTLCache(maxsize=5000, ttl=86400)  # 24h
_session_count_cache = TTLCache(maxsize=5000, ttl=3600)     # 1h

MAX_SUGGESTIONS_PER_SESSION = 3  # 首月保守

# ── CTR stats 缓存（30s 刷新）──
_stats_cache = TTLCache(maxsize=100, ttl=30)

# ── 负反馈关键词 ──
NEGATIVE_KEYWORDS = ["别推了", "不要推荐", "烦", "滚", "闭嘴", "别说了", "别推了谢谢", "不用推荐"]

# ── 主动询问穿透词 ──
PROACTIVE_KEYWORDS = ["优惠", "活动", "充值", "办卡", "有什么套餐", "划算"]


@dataclass
class Suggestion:
    id: str
    type: str
    group: str
    base_priority: float
    reason: str = ""
    detail: str = ""
    # 运行时填充
    final_score: float = 0
    level: str = ""            # strong / soft
    rendered_text: str = ""    # 模板渲染后的文案
    is_money: bool = False


@dataclass
class DecisionContext:
    intent: str = ""
    session_id: str = ""
    paper_id: str = ""
    user_message: str = ""
    balance: float | None = None
    hour: int = 0
    features: dict = field(default_factory=dict)
    profile: dict = field(default_factory=dict)


# ── 冷却 ──────────────────────────────────────────────

def _cooldown_key(suggestion_type: str, paper_id: str, session_id: str) -> str:
    return f"cd:{paper_id}:{session_id}:{suggestion_type}"


def is_cooled_down(suggestion_type: str, paper_id: str, session_id: str) -> bool:
    key = _cooldown_key(suggestion_type, paper_id, session_id)
    return key in _cooldown_cache


def mark_cooled_down(suggestion_type: str, paper_id: str, session_id: str):
    ttl = COOLDOWN_SECONDS.get(suggestion_type, 300)
    key = _cooldown_key(suggestion_type, paper_id, session_id)
    _cooldown_cache[key] = time.monotonic()


# ── 全局冷却 ──────────────────────────────────────────

def check_negative_feedback(user_message: str, session_id: str):
    msg = user_message.lower()
    # 防误触发：要求完整匹配或足够长的关键词
    for kw in NEGATIVE_KEYWORDS:
        if kw in msg and len(kw) >= 2:
            _master_cooldown_cache[f"master:{session_id}"] = True
            logger.info(f"全局冷却触发: session={session_id} keyword={kw}")
            return True
    return False


def is_master_cooled(session_id: str) -> bool:
    return f"master:{session_id}" in _master_cooldown_cache


def should_bypass_cooldown(user_message: str) -> bool:
    return any(kw in user_message for kw in PROACTIVE_KEYWORDS)


# ── Session 推荐次数 ──────────────────────────────────

def _session_count_key(session_id: str) -> str:
    return f"scount:{session_id}"


def check_session_limit(session_id: str) -> bool:
    key = _session_count_key(session_id)
    count = _session_count_cache.get(key, 0)
    return count < MAX_SUGGESTIONS_PER_SESSION


def increment_session_count(session_id: str):
    key = _session_count_key(session_id)
    _session_count_cache[key] = _session_count_cache.get(key, 0) + 1


# ── CTR Stats ─────────────────────────────────────────

@dataclass
class SuggestionStats:
    show: int = 0
    click: int = 0
    conversion: int = 0


def get_cached_stats(suggestion_type: str) -> SuggestionStats | None:
    """当前返回空（埋点数据积累后再接入）"""
    return _stats_cache.get(suggestion_type)


# ── 评分 ──────────────────────────────────────────────

def score_suggestion(s: Suggestion, ctx: DecisionContext, stats: SuggestionStats | None = None) -> float:
    score = s.base_priority
    features = ctx.features

    # 状态加成
    boosts = 0.0
    if features.get("is_low_balance") and s.type == "recharge":
        boosts += 0.15
    if features.get("is_night") and s.type in ("all_night", "overnight_game"):
        boosts += 0.1
    if features.get("is_regular") and s.type == "continue_game":
        boosts += 0.1
    if s.type == "pair_drink" and ctx.profile.get("drinks"):
        boosts += 0.1

    # 总 boost 上限 0.4
    boosts = min(boosts, 0.4)
    score += boosts

    # CTR 加成
    if stats and stats.show >= 30:
        ctr = (stats.click + 1) / (stats.show + 10)  # 拉普拉斯，先验 10%
        ctr_boost = (ctr * 10) - 1
        if stats.show < 50:
            # 保护期：前 50 次只允许正向 boost
            score += max(0, min(0.15, ctr_boost))
        else:
            score += max(-0.05, min(0.15, ctr_boost))

    return min(score, 1.5)


# ── 条件过滤 ──────────────────────────────────────────

def _passes_conditions(s: Suggestion, ctx: DecisionContext) -> bool:
    # 余额充足不推充值
    if s.type == "recharge" and ctx.balance is not None and ctx.balance > 100:
        return False
    # 白天不推通宵
    if s.type in ("all_night", "all_night_info") and ctx.hour < 20:
        return False
    # offline 不推消费
    if ctx.features.get("is_offline") and s.group in ("money", "consumption"):
        return False
    # 画像过时不引用画像类建议
    if ctx.features.get("is_profile_stale") and s.type in ("continue_game", "pair_drink", "suggest_favorite"):
        return False
    return True


# ── 动态 TopK ─────────────────────────────────────────

def dynamic_topk(ctx: DecisionContext) -> int:
    if ctx.intent == "fault":
        return 0
    if ctx.features.get("is_idle"):
        return 0
    if ctx.features.get("is_offline"):
        return 0
    if ctx.intent in ("billing", "faq"):
        return 1
    return 2


# ── 主决策函数 ────────────────────────────────────────

def decide(suggestions: list[Suggestion], ctx: DecisionContext) -> list[Suggestion]:
    """
    唯一决策入口。
    输入候选 suggestions，输出审批通过的列表（带 final_score 和 level）。
    """
    # 0. 负反馈检查
    if ctx.user_message:
        check_negative_feedback(ctx.user_message, ctx.session_id)

    # 0.5 全局冷却（主动询问可穿透）
    if is_master_cooled(ctx.session_id) and not should_bypass_cooldown(ctx.user_message):
        return []

    # 1. session 次数上限
    if not check_session_limit(ctx.session_id):
        return []

    # 2. 场景黑名单
    blacklisted = SCENE_BLACKLIST.get(ctx.intent, [])
    filtered = [s for s in suggestions if s.group not in blacklisted]

    # 3. 条件过滤
    filtered = [s for s in filtered if _passes_conditions(s, ctx)]

    # 4. 画像过时过滤
    if ctx.features.get("is_profile_stale"):
        filtered = [s for s in filtered if s.type not in ("continue_game", "pair_drink", "suggest_favorite")]

    # 5. 冷却过滤
    filtered = [s for s in filtered if not is_cooled_down(s.type, ctx.paper_id, ctx.session_id)]

    # 6. 评分排序
    for s in filtered:
        s.final_score = score_suggestion(s, ctx, get_cached_stats(s.type))
    filtered.sort(key=lambda x: x.final_score, reverse=True)

    # 6.5 探索（epsilon-greedy 5%）：偶尔让低分建议曝光，避免 CTR 自锁
    import random
    if filtered and len(filtered) > 1 and random.random() < 0.05:
        # 随机交换第 1 和随机位置
        idx = random.randint(1, len(filtered) - 1)
        top_id, explore_id = filtered[0].id, filtered[idx].id
        filtered[0], filtered[idx] = filtered[idx], filtered[0]
        logger.info(f"探索触发: 提升 {explore_id} (原#{idx}) ↔ 降级 {top_id} (原#0)")

    # 7. 策略组互斥（每组只取最高分）
    seen_groups: set[str] = set()
    result = []
    for s in filtered:
        if s.group in seen_groups:
            continue
        seen_groups.add(s.group)
        result.append(s)

    # 8. 动态 TopK
    top_k = dynamic_topk(ctx)
    approved = result[:top_k]

    # 9. 分级
    for s in approved:
        s.level = "strong" if s.final_score >= 0.7 else "soft"

    # 10. 标记冷却 + 计数
    for s in approved:
        mark_cooled_down(s.type, ctx.paper_id, ctx.session_id)
        increment_session_count(ctx.session_id)

    return approved
