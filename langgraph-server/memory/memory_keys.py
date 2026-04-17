"""
记忆系统 Key 枚举 — 所有合法 key 的常量定义
每条 fact 的 key 必须是 MemoryKey 成员，value 承载变化。
"""

from enum import Enum


class MemoryKey(str, Enum):
    # ── food ──
    FAVORITE_DRINKS = "favorite_drinks"      # array
    FAVORITE_SNACKS = "favorite_snacks"      # array
    DISLIKE_FOODS   = "dislike_foods"         # array
    LAST_ORDER      = "last_order"            # string

    # ── game ──
    MAIN_GAME       = "main_game"            # string
    PLAYED_GAMES    = "played_games"         # array
    PREFERRED_GENRE = "preferred_genre"      # string

    # ── seat ──
    PREFERRED_SEAT  = "preferred_seat"       # string
    PREFERRED_ZONE  = "preferred_zone"       # string

    # ── spending ──
    LAST_BALANCE    = "last_balance"          # string
    MEMBERSHIP_TIER = "membership_tier"      # string

    # ── social ──
    FREQUENT_PARTNERS = "frequent_partners"  # array
    AVG_GROUP_SIZE    = "avg_group_size"      # string

    # ── style ──
    PREFERRED_TIME    = "preferred_time"      # string: evening / overnight / afternoon
    SESSION_FREQUENCY = "session_frequency"  # string: weekly / daily
    VISIT_COUNT       = "visit_count"         # string


# ── key → 元信息映射 ──

KEY_META: dict[MemoryKey, dict] = {}

def _m(key: MemoryKey, *, value_type: str = "string", category: str,
       scope: str = "syncable", expire_days: int | None = None):
    KEY_META[key] = {
        "category": category,
        "value_type": value_type,
        "scope": scope,
        "expire_days": expire_days,
    }

# food
_m(MemoryKey.FAVORITE_DRINKS, value_type="array", category="food")
_m(MemoryKey.FAVORITE_SNACKS, value_type="array", category="food")
_m(MemoryKey.DISLIKE_FOODS,   value_type="array", category="food")
_m(MemoryKey.LAST_ORDER,      category="food", expire_days=30)

# game
_m(MemoryKey.MAIN_GAME,       category="game")
_m(MemoryKey.PLAYED_GAMES,    value_type="array", category="game")
_m(MemoryKey.PREFERRED_GENRE, category="game")

# seat (local scope)
_m(MemoryKey.PREFERRED_SEAT,  category="seat", scope="local")
_m(MemoryKey.PREFERRED_ZONE,  category="seat", scope="local")

# spending
_m(MemoryKey.LAST_BALANCE,    category="spending", expire_days=7)
_m(MemoryKey.MEMBERSHIP_TIER, category="spending")

# social (local scope)
_m(MemoryKey.FREQUENT_PARTNERS, value_type="array", category="social", scope="local")
_m(MemoryKey.AVG_GROUP_SIZE,    category="social", scope="local")

# style
_m(MemoryKey.PREFERRED_TIME,    category="style")
_m(MemoryKey.SESSION_FREQUENCY, category="style")
_m(MemoryKey.VISIT_COUNT,       category="style")

# 合法 key 集合（用于快速校验）
VALID_KEYS: set[str] = {k.value for k in MemoryKey}

# array 类型 key 集合
ARRAY_KEYS: set[str] = {k.value for k, m in KEY_META.items() if m["value_type"] == "array"}
