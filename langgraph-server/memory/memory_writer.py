"""
记忆写入器 — Session 结束时从对话+工具结果提取事实，UPSERT 到 memory_facts

采集流程：
1. 从 conversation_messages 取本次会话的所有消息
2. Step 1: 从 tool_calls 结构化提取
3. Step 2: 从用户消息正则提取
4. 去重合并 → UPSERT → 记录变更日志
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone

from core.db_pool import get_pool
from memory.memory_keys import MemoryKey, KEY_META, ARRAY_KEYS

logger = logging.getLogger(__name__)

# site_id 由会话绑定（user_sessions.store_id），不再用模块级常量。
# 多店部署下模块级写死会导致所有 fact 串店，P0-B 修复。

# ── Step 1: tool_calls → fact 映射 ──────────────────────

TOOL_EXTRACTION_RULES: dict[str, list[dict]] = {
    "billing.balance": [
        {"category": "spending", "key": MemoryKey.LAST_BALANCE,
         "value_path": "balance", "value_type": "string"},
    ],
    "food.create_order": [
        {"category": "food", "key": MemoryKey.LAST_ORDER,
         "value_path": "order_summary", "value_type": "string"},
    ],
}


def _extract_value(data: dict, path: str) -> str | None:
    """从嵌套 dict 按 dot path 取值"""
    parts = path.split(".")
    cur = data
    for p in parts:
        if isinstance(cur, dict):
            cur = cur.get(p)
        else:
            return None
    return str(cur) if cur is not None else None


def _extract_from_tool_calls(messages: list[dict]) -> list[dict]:
    """从消息的 tools_called 字段提取 facts"""
    facts = []
    for msg in messages:
        tools = msg.get("tools_called")
        if not tools:
            continue
        # tools_called 可能是 list[str] 也可能是 list[dict]
        for tool in tools:
            if isinstance(tool, str):
                tool_name = tool
                result = {}
            elif isinstance(tool, dict):
                tool_name = tool.get("name", "")
                result = tool.get("result", {})
            else:
                continue
            rules = TOOL_EXTRACTION_RULES.get(tool_name, [])
            for rule in rules:
                value = _extract_value(result, rule["value_path"]) if result else None
                if value:
                    meta = KEY_META.get(rule["key"], {})
                    facts.append({
                        "category": rule["category"],
                        "key": rule["key"].value if isinstance(rule["key"], MemoryKey) else rule["key"],
                        "value": value,
                        "value_type": rule.get("value_type", "string"),
                        "source": "inferred",
                        "scope": meta.get("scope", "syncable"),
                    })
    return facts


# ── Step 2: 正则提取 ──────────────────────────────────

# 游戏关键词（复用 conversation_store.py 的模式）
_GAME_PATTERNS = {
    r"LOL|英雄联盟": "英雄联盟",
    r"CS2|CSGO|CS:GO|反恐精英": "CS2",
    r"APEX|Apex英雄": "APEX",
    r"VALORANT|无畏契约|瓦罗兰特": "VALORANT",
    r"PUBG|绝地求生|吃鸡": "PUBG",
    r"永劫无间|永劫": "永劫无间",
    r"原神": "原神",
    r"黑神话|悟空": "黑神话悟空",
    r"DOTA": "DOTA2",
    r"怪物猎人|怪猎|MHW": "怪物猎人",
    r"DNF|地下城": "DNF",
}

_DRINK_NAMES = {"可乐", "雪碧", "红牛", "奶茶", "咖啡", "矿泉水"}

_FOOD_LIKE_RE = re.compile(
    r"(?:我要|来[一杯份个瓶]|给我|喜欢[喝吃]?|想[喝吃]|老样子|爱[喝吃])\s*"
    r"(可乐|雪碧|红牛|奶茶|咖啡|矿泉水|炸鸡|薯片|泡面|鸡排|热狗|汉堡)"
)
_FOOD_DISLIKE_RE = re.compile(
    r"(?:不[要喝吃想]|别给我|不喜欢|讨厌)\s*"
    r"(可乐|雪碧|红牛|奶茶|咖啡|炸鸡|薯片|泡面)"
)
_TIME_RE = re.compile(r"通宵|包夜|过夜")
_SEAT_RE = re.compile(r"(?:老位置|还是|老地方|坐)\s*([A-Z]\d{1,3})")
_GROUP_RE = re.compile(r"(\d)[个人].*朋友|和(\d)个|(\d)人.*开黑")


def _extract_from_text(messages: list[dict]) -> list[dict]:
    """从用户消息正则提取 facts"""
    human_texts = [m["content"] for m in messages if m.get("role") == "human" and m.get("content")]
    all_text = " ".join(human_texts)
    facts = []

    # 游戏
    for pattern, game_name in _GAME_PATTERNS.items():
        if re.search(pattern, all_text, re.IGNORECASE):
            facts.append({
                "category": "game", "key": MemoryKey.PLAYED_GAMES.value,
                "value": json.dumps([game_name], ensure_ascii=False),
                "value_type": "array", "source": "inferred", "scope": "syncable",
            })

    # 食物喜好
    for m in _FOOD_LIKE_RE.finditer(all_text):
        item = m.group(1)
        key = MemoryKey.FAVORITE_DRINKS.value if item in _DRINK_NAMES else MemoryKey.FAVORITE_SNACKS.value
        facts.append({
            "category": "food", "key": key,
            "value": json.dumps([item], ensure_ascii=False),
            "value_type": "array", "source": "explicit", "scope": "syncable",
        })

    # 食物讨厌
    for m in _FOOD_DISLIKE_RE.finditer(all_text):
        facts.append({
            "category": "food", "key": MemoryKey.DISLIKE_FOODS.value,
            "value": json.dumps([m.group(1)], ensure_ascii=False),
            "value_type": "array", "source": "explicit", "scope": "syncable",
        })

    # 时段
    if _TIME_RE.search(all_text):
        facts.append({
            "category": "style", "key": MemoryKey.PREFERRED_TIME.value,
            "value": "overnight", "value_type": "string",
            "source": "inferred", "scope": "syncable",
        })

    # 座位
    seat_m = _SEAT_RE.search(all_text)
    if seat_m:
        facts.append({
            "category": "seat", "key": MemoryKey.PREFERRED_SEAT.value,
            "value": seat_m.group(1), "value_type": "string",
            "source": "explicit", "scope": "local",
        })

    # 人数
    group_m = _GROUP_RE.search(all_text)
    if group_m:
        n = int(group_m.group(1) or group_m.group(2) or group_m.group(3))
        facts.append({
            "category": "social", "key": MemoryKey.AVG_GROUP_SIZE.value,
            "value": str(n + 1), "value_type": "string",
            "source": "inferred", "scope": "local",
        })

    return facts


# ── 去重合并 ──────────────────────────────────────────

def _dedup_facts(facts: list[dict]) -> list[dict]:
    """按 (category, key) 去重；source 优先级：explicit_user > explicit > inferred；array 值合并。

    explicit_user：用户主动通过"记住 X"等触发词或隐式陈述句明说的偏好，置信度最高
    explicit：    系统从工具结果直接读出的事实（如 user.init 返回的 sex/age）
    inferred：    从对话文本归纳推断（如发现用户点过 3 次可乐 → 推断喜欢可乐）
    """
    priority = {"explicit_user": 3, "explicit": 2, "inferred": 1}
    merged: dict[tuple[str, str], dict] = {}
    for f in facts:
        ck = (f["category"], f["key"])
        if ck not in merged:
            merged[ck] = f
        else:
            existing = merged[ck]
            f_pri = priority.get(f["source"], 0)
            ex_pri = priority.get(existing["source"], 0)
            if f_pri > ex_pri:
                merged[ck] = f
            elif f["value_type"] == "array" and existing["value_type"] == "array":
                # 合并 array values
                try:
                    old_arr = json.loads(existing["value"])
                    new_arr = json.loads(f["value"])
                    combined = list(dict.fromkeys(old_arr + new_arr))  # 保序去重
                    existing["value"] = json.dumps(combined, ensure_ascii=False)
                except (json.JSONDecodeError, TypeError):
                    logger.warning(
                        "dedup array merge 解析失败，保留旧值: key=%s old=%r new=%r",
                        f.get("key"), existing.get("value"), f.get("value"),
                    )
    return list(merged.values())


# ── UPSERT ──────────────────────────────────────────

def _compute_expired_at(key: str) -> datetime | None:
    """根据 key 计算过期时间"""
    meta = KEY_META.get(MemoryKey(key)) if key in {k.value for k in MemoryKey} else None
    if meta and meta.get("expire_days"):
        return datetime.now(tz=timezone.utc) + timedelta(days=meta["expire_days"])
    return None


async def _upsert_fact(
    conn,
    paper_id: str,
    fact: dict,
    conversation_id: str,
    site_id: str = "",
) -> None:
    """写入单条 fact + 记录变更日志。site_id 由会话绑定，用于多店隔离。"""
    category = fact["category"]
    key = fact["key"]
    value = fact["value"]
    value_type = fact.get("value_type", "string")
    source = fact.get("source", "inferred")
    scope = fact.get("scope", "syncable")
    expired_at = _compute_expired_at(key)

    # 读旧值（用于日志和 array merge）
    old_row = await conn.fetchrow(
        "SELECT value, value_type, confidence FROM memory_facts WHERE paper_id=$1 AND category=$2 AND key=$3",
        paper_id, category, key,
    )
    old_value = old_row["value"] if old_row else None

    # array merge 在 Python 侧处理
    if value_type == "array" and old_row and old_row["value_type"] == "array":
        try:
            old_arr = json.loads(old_row["value"])
            new_arr = json.loads(value)
            combined = list(dict.fromkeys(old_arr + new_arr))[:20]
            value = json.dumps(combined, ensure_ascii=False)
        except (json.JSONDecodeError, TypeError):
            logger.warning(
                "upsert array merge 解析失败，用新值覆盖: paper_id=%s key=%s old=%r new=%r",
                paper_id, key, old_row["value"], value,
            )

    # confidence: explicit_user / explicit 都给 1.0，inferred 渐增
    if source in ("explicit_user", "explicit"):
        confidence = 1.0
    elif old_row:
        confidence = min(old_row["confidence"] + 0.1, 0.9)
    else:
        confidence = 0.5

    source_count_expr = "1" if not old_row else "memory_facts.source_count + 1"

    await conn.execute(f"""
        INSERT INTO memory_facts
            (paper_id, category, key, value, value_type, confidence, source, source_count,
             scope, origin_site_id, sync_status, expired_at)
        VALUES ($1, $2, $3, $4, $5, $6, $7, 1, $8, $9, 'pending', $10)
        ON CONFLICT (paper_id, category, key) DO UPDATE SET
            value = $4,
            value_type = $5,
            confidence = $6,
            source = $7,
            source_count = {source_count_expr},
            scope = $8,
            sync_status = 'pending',
            sync_version = memory_facts.sync_version + 1,
            expired_at = $10,
            updated_at = NOW()
    """, paper_id, category, key, value, value_type, confidence, source,
         scope, site_id or None, expired_at)

    # 记录变更日志
    action = "create" if not old_row else ("merge" if value_type == "array" else "update")
    await conn.execute("""
        INSERT INTO memory_fact_log (paper_id, action, category, key, old_value, new_value, trigger, conversation_id)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
    """, paper_id, action, category, key, old_value, value, "session_end", conversation_id)


# ── 公共 API：caller 已构造好的 facts 批量写入 ──────────

async def save_facts(
    paper_id: str,
    facts: list[dict],
    conversation_id: str = "",
    site_id: str = "",
) -> int:
    """直接持久化 caller 构造好的 facts list。

    用途：上游来源（如 intake 拿到 user.init 返回的 demographics）需要
    立刻落 memory_facts，不走 extract_and_save_facts 那套 session_end
    LLM/regex/rules 提取链路。

    与 extract_and_save_facts 区别：
    - extract_and_save_facts：从 messages 提取 → 用于会话结束时
    - save_facts：caller 提供 facts list → 用于 intake / 显式声明等场景

    身份校验：调用方负责（intake 阶段 paper_id 已经经 8圈 queryClientUser
    认证，user_profiles 行也会被 user.init 创建，免重复查）。

    返回成功写入条数。
    """
    if not facts or not paper_id:
        return 0
    pool = await get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            for fact in facts:
                await _upsert_fact(
                    conn, paper_id, fact,
                    conversation_id=conversation_id, site_id=site_id,
                )
    return len(facts)


# ── 主入口 ──────────────────────────────────────────

async def extract_and_save_facts(
    conversation_id: str,
    paper_id: str,
    trigger: str = "session_end",
    session_id: int | None = None,
    site_id: str = "",
) -> dict:
    """
    从一次会话中提取事实并写入 memory_facts。
    支持通过 session_id 或 conversation_id 定位会话。
    site_id 优先用调用方传入值，否则从 user_sessions.store_id 查（多店隔离）。
    返回 {"facts_count": int, "facts": [...]}
    """
    if not paper_id:
        return {"facts_count": 0, "facts": []}

    pool = await get_pool()

    # 身份校验：只信任通过 8圈 queryClientUser 认证过的 paper_id
    # user_profiles 仅在 user.init（经 queryClientUser 后）才会创建
    async with pool.acquire() as conn:
        verified = await conn.fetchval(
            "SELECT 1 FROM user_profiles WHERE paper_id = $1", paper_id
        )
    if not verified:
        logger.debug("extract_and_save_facts: paper_id=%s 未通过身份认证，跳过写入", paper_id)
        return {"facts_count": 0, "facts": [], "skipped": "unverified_user"}

    # 取本次会话的消息 + 会话所属门店
    # 定位优先级：session_id（调用方显式传入）> conversation_id 反查 > paper_id 最新 session（兜底）
    # Why: 之前 session_id=None 时直接用 paper_id 最新 session，当用户并发多个会话时
    # 会把 A 会话的事实写到 B 会话里；必须先靠 conversation_id（user_sessions.conversation_id，
    # 有索引 idx_sessions_conv）精确定位。
    async with pool.acquire() as conn:
        resolved_session_id = session_id
        if not resolved_session_id and conversation_id:
            resolved_session_id = await conn.fetchval("""
                SELECT id FROM user_sessions
                WHERE paper_id = $1 AND conversation_id = $2
                ORDER BY created_at DESC LIMIT 1
            """, paper_id, conversation_id)
            if not resolved_session_id:
                logger.warning(
                    "extract_and_save_facts: conversation_id=%s 未匹配到 user_sessions，"
                    "退回 paper_id=%s 最新 session（可能导致跨会话写错）",
                    conversation_id, paper_id,
                )

        if resolved_session_id:
            rows = await conn.fetch("""
                SELECT role, content, intent, tools_called, metadata
                FROM conversation_messages
                WHERE session_id = $1
                ORDER BY created_at
            """, resolved_session_id)
            session_store_id = await conn.fetchval(
                "SELECT store_id FROM user_sessions WHERE id = $1", resolved_session_id
            )
        else:
            rows = await conn.fetch("""
                SELECT role, content, intent, tools_called, metadata
                FROM conversation_messages
                WHERE session_id = (
                    SELECT id FROM user_sessions WHERE paper_id = $1 ORDER BY created_at DESC LIMIT 1
                )
                ORDER BY created_at
            """, paper_id)
            session_store_id = await conn.fetchval("""
                SELECT store_id FROM user_sessions
                WHERE paper_id = $1 ORDER BY created_at DESC LIMIT 1
            """, paper_id)

    # site_id 优先级：调用方显式传入 > 会话绑定的 store_id > 空
    effective_site_id = site_id or (session_store_id or "")

    if not rows:
        logger.debug("extract_and_save_facts: 会话 %s 无消息", conversation_id)
        return {"facts_count": 0, "facts": []}

    messages = [
        {
            "role": r["role"],
            "content": r["content"] or "",
            "intent": r["intent"] or "",
            "tools_called": r["tools_called"] or [],
            "metadata": r["metadata"] or "{}",
        }
        for r in rows
    ]

    # Step 1 + Step 2 提取
    facts_from_tools = _extract_from_tool_calls(messages)
    facts_from_text = _extract_from_text(messages)

    # 去重合并（text 在前，tool 在后 — explicit 优先于 inferred）
    all_facts = _dedup_facts(facts_from_text + facts_from_tools)

    if not all_facts:
        logger.debug("extract_and_save_facts: 会话 %s 未提取到 facts", conversation_id)
        return {"facts_count": 0, "facts": []}

    # UPSERT 写入
    async with pool.acquire() as conn:
        async with conn.transaction():
            for fact in all_facts:
                try:
                    await _upsert_fact(conn, paper_id, fact, conversation_id, effective_site_id)
                except Exception:
                    logger.warning("upsert_fact 失败: paper_id=%s key=%s", paper_id, fact.get("key"), exc_info=True)

    logger.info(
        "extract_and_save_facts: paper_id=%s conv=%s site_id=%s facts=%d",
        paper_id, conversation_id, effective_site_id or "-", len(all_facts),
    )
    return {"facts_count": len(all_facts), "facts": all_facts, "site_id": effective_site_id}
