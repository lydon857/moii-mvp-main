"""
记忆系统 Key 枚举 — 所有合法 key 的常量定义
每条 fact 的 key 必须是 MemoryKey 成员，value 承载变化。
"""

from enum import Enum


class MemoryKey(str, Enum):
    # ── demographics (T1 #96) ──
    # 由 user.init 上游字段回写：gender / age / account_level / area_name
    # 4 个均属普通个人信息，非 PIPL 第 28 条敏感类目，无需 opt-in
    # health 维度（HEIGHT_CM/WEIGHT_KG/BODY_FAT_PCT/HEALTH_TAGS/DIETARY_PREF）
    # 涉敏感个人信息，待 docs/architecture/health-data-privacy.md 过审后补
    #
    # ⚠️ sex 双 schema 警告：
    #   - users 表 sex 字段是 INT（0=未知/1=男/2=女），由 user.init 写，legacy
    #   - memory_facts 这里的 sex value 是 string enum（'male' / 'female'），T1 新规范
    #   consumer（dispatcher / food filter / T4 等）必须从 memory_facts 读 string，
    #   不要混读 users.sex INT。users.sex 视为 legacy 不再扩展。
    SEX             = "sex"                   # string enum: male / female（未知不写）
    AGE_RANGE       = "age_range"             # string: 16-17 / 18-24 / 25-34 / 35-44 / 45-54 / 55+
    ACCOUNT_LEVEL   = "account_level"         # string: 普通会员/银卡会员/金卡会员/钻石会员（LEVEL_CN 白名单内才写）
    AREA_NAME       = "area_name"             # string: 用户上机所在区域（普通区 / 电竞区 / VIP 区 / 楼层），**不是**城市/地址

    # ── food ──
    FAVORITE_DRINKS = "favorite_drinks"      # array
    FAVORITE_SNACKS = "favorite_snacks"      # array
    DISLIKE_FOODS   = "dislike_foods"         # array
    LAST_ORDER      = "last_order"            # string
    # 纯口味偏好（辣/甜/清淡/油腻 等）— 用于个性化推荐
    # **非健康敏感**：跟 DIETARY_PREF（health 维度，医嘱型饮食如糖尿病/低蛋白/过敏）区分
    # health-data-privacy.md §2 line 22 明确：「纯偏好（素食、无辣）算一般个人信息」
    # 即 TASTE_PREF 落 food 一般维度，不需要 opt-in / 加密 / 删除 API 等敏感特殊处理
    TASTE_PREF      = "taste_pref"            # array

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
    POLICY_HISTORY    = "policy_history"      # array: 历次 S1 同问异答 dispatcher 选过的 policy_id（#425）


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

# demographics (T1 #96) — local scope（每店独立，不跨店 sync）
_m(MemoryKey.SEX,             category="demographics", scope="local")
_m(MemoryKey.AGE_RANGE,       category="demographics", scope="local")
_m(MemoryKey.ACCOUNT_LEVEL,   category="demographics", scope="local")
_m(MemoryKey.AREA_NAME,       category="demographics", scope="local")

# food
_m(MemoryKey.FAVORITE_DRINKS, value_type="array", category="food")
_m(MemoryKey.FAVORITE_SNACKS, value_type="array", category="food")
_m(MemoryKey.DISLIKE_FOODS,   value_type="array", category="food")
_m(MemoryKey.LAST_ORDER,      category="food", expire_days=30)
_m(MemoryKey.TASTE_PREF,      value_type="array", category="food")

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
_m(MemoryKey.POLICY_HISTORY,    value_type="array", category="style")

# 合法 key 集合（用于快速校验）
VALID_KEYS: set[str] = {k.value for k in MemoryKey}

# array 类型 key 集合
ARRAY_KEYS: set[str] = {k.value for k, m in KEY_META.items() if m["value_type"] == "array"}
