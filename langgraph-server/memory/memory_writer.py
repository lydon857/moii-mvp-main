"""
记忆写入器 — Session 结束时从对话+工具结果提取事实，UPSERT 到 memory_facts

采集流程：
1. 从 conversation_messages 取本次会话的所有消息
2. Step 1: 从 tool_calls 结构化提取
3. Step 2: 从用户消息正则提取
4. 去重合并 → UPSERT → 记录变更日志
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone

import asyncpg

from core import fact_store
from core.db_pool import get_pool
from memory.memory_keys import MemoryKey, KEY_META, ARRAY_KEYS

logger = logging.getLogger(__name__)


# [M3-T0 / MOII-305] memory_facts 表的 fact_store 配置
# 占位符顺序按 unique_key_columns + value_columns（共 12 个 $1-$12）
_MEMORY_FACTS_CONFIG = fact_store.FactStoreConfig(
    table_name="memory_facts",
    log_table="memory_fact_log",
    unique_key_columns=["paper_id", "category", "key"],
    value_columns=[
        "value", "value_type", "confidence", "source", "source_count",
        "scope", "origin_site_id", "sync_status", "expired_at",
    ],
    log_value_columns=["old_value", "new_value", "trigger", "conversation_id"],
)


# ── 重试参数（方案 B：仅连接级错误重试） ───────────────────
# 方案选择记录：
#   - reviewer 现状描述属实：无失败重试机制，DB 短暂不可用时 fact 丢写
#   - 选方案 B（连接级错误才 retry）—— 实用、覆盖 99% 真实失败
#   - 已知边界：server 已 COMMIT + ack 丢失场景重试会重复累加
#     sync_version / 多写 fact_log 一行（千分之一概率；source_count 已用
#     SQL atomic 累加抵抗 read-then-write race，但 commit-loss 仍有边界）
#   - 完整幂等需 request_id 维度去重（方案 A，1.5d）—— 当前不做
#
# 默认 3 次（总 backoff 0.7s）覆盖典型抖动。
# chaos 测试 / 长时间 pause 场景可通过 MEMORY_WRITER_RETRY_MAX_ATTEMPTS env var
# 临时调大到 6+（总 backoff 6.3s+ 可覆盖 5s pause），prod 不应改默认（会拖响应时间）。
_RETRY_MAX_ATTEMPTS_DEFAULT = 3
_RETRY_BASE_DELAY_SEC_DEFAULT = 0.1   # backoff: 0.1 → 0.2 → 0.4 → 0.8 → 1.6 → 3.2 (s)

# asyncpg 连接级异常 + 底层 socket / 超时；不含业务异常（IntegrityError 等）
_RETRYABLE_EXCEPTIONS: tuple[type[BaseException], ...] = (
    asyncpg.PostgresConnectionError,
    asyncpg.InterfaceError,           # "connection is closed" 之类
    OSError,                          # ConnectionResetError / BrokenPipeError 等
    asyncio.TimeoutError,
)


def _retry_config() -> tuple[int, float]:
    """每次读 env var（让 test 用 monkeypatch.setenv 直接切换，无需 reload）。"""
    return (
        int(os.getenv("MEMORY_WRITER_RETRY_MAX_ATTEMPTS", str(_RETRY_MAX_ATTEMPTS_DEFAULT))),
        float(os.getenv("MEMORY_WRITER_RETRY_BASE_DELAY_SEC", str(_RETRY_BASE_DELAY_SEC_DEFAULT))),
    )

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
    # 动词部分：我要 / 来 / 给我 / 喜欢[喝吃]? / 想[喝吃] / 老样子 / 爱[喝吃]
    # 量词部分（可选）：[数字][杯份个瓶罐] —— 支持"来一杯/来 2 瓶/来三个 X"
    # 原 [一杯份个瓶] 是字符集只匹配 1 字，"来一杯可乐"会失败（剩"杯可乐"对不上）
    r"(?:我要|来\s*[一二三四五六七八九十两\d]+\s*[杯份个瓶罐]?|来|给我|喜欢[喝吃]?|想[喝吃]|老样子|爱[喝吃])\s*"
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


# value 大小上限（字符数；UTF-8 中文约 30KB bytes）
# 入口 + array merge 后都按此 cap 检查
_MAX_VALUE_CHARS = 10000


async def _upsert_fact(
    conn,
    paper_id: str,
    fact: dict,
    conversation_id: str,
    site_id: str = "",
) -> None:
    """写入单条 fact + 记录变更日志。site_id 由会话绑定，用于多店隔离。

    入口 validation（防 caller 传脏数据导致 silent 写空 / DB IntegrityError / 高基数等）：
    - value=None 或 fact 缺 "value" key → raise ValueError（caller 应 try/except 兜底）
    - value 非 str 类型 → raise ValueError（asyncpg 绑定到 TEXT 列要求 str）
    - value_type=array 且 value 非合法 JSON list → raise ValueError（PR #137 2nd P2-B）
      防御场景：首次插入若不验 JSON，无效 string 会被当 array 写库，下游消费时
      json.loads 失败回退到 raw string，行为不可预期
    - value 是 string 且 > 10000 字符 → 截断 + warn（保留前 9986 + "...[truncated]"）
    - value 是 array 且 > 10000 字符（序列化后）→ raise ValueError（复杂截断不稳定）
    - caller 传 fact["confidence"] 越界 [0,1] → clamp + warn（dead code 防御性；当前 _upsert_fact
      用 source 推 desired_confidence，不读 fact["confidence"]——但 clamp 保留入参以防 future 误用）

    Merge 路径并发保护（PR #137 2nd P2-A）：
    - array merge 路径前用 pg_advisory_xact_lock(hashtext(paper_id:category:key)) 串行化
      同 (paper_id, category, key) 的 SELECT-compute-UPSERT 三段，防 union 丢 item
    - 锁在 conn.transaction 结束（commit/rollback）自动释放，跨 key 完全并发
    - string / 首次插入路径不加锁（UPSERT ON CONFLICT 内置 row-lock 已够）

    Merge 后 validation（PR #137 1st P2）：
    - array merge 后 combined 仍超 10000 字符 → raise ValueError
      （旧值 9KB + 新值 5KB 各自单独过入参 check，merge 后绕过的漏洞）
    """
    # ── validation (入口防御) ──────────────────────────────
    if "value" not in fact or fact["value"] is None:
        raise ValueError(
            f"fact missing or null value: category={fact.get('category')!r} "
            f"key={fact.get('key')!r} (use try/except to handle)"
        )

    value = fact["value"]
    # value 必须 str（asyncpg 绑定到 TEXT 列；非 str 会在 SQL 层抛
    # InvalidParameterValueError，比早期 ValueError 难定位）
    if not isinstance(value, str):
        raise ValueError(
            f"fact value must be str, got {type(value).__name__}: "
            f"category={fact.get('category')!r} key={fact.get('key')!r} "
            f"(use json.dumps for array/dict before passing)"
        )

    value_type = fact.get("value_type", "string")

    # array 必须是合法 JSON list（首次插入不走 merge → 之前无 JSON 验，会写脏数据）
    if value_type == "array":
        try:
            _parsed = json.loads(value)
        except (json.JSONDecodeError, TypeError) as exc:
            raise ValueError(
                f"array value is not valid JSON: category={fact.get('category')!r} "
                f"key={fact.get('key')!r} (use json.dumps(list) before passing)"
            ) from exc
        if not isinstance(_parsed, list):
            raise ValueError(
                f"array value must be a JSON list, got {type(_parsed).__name__}: "
                f"category={fact.get('category')!r} key={fact.get('key')!r}"
            )

    # 大文本处理：string 截断；array refuse（复杂截断对 JSON 结构不安全）
    if len(value) > _MAX_VALUE_CHARS:
        if value_type == "array":
            raise ValueError(
                f"array value too large ({len(value)} chars, max {_MAX_VALUE_CHARS}): "
                f"category={fact.get('category')!r} key={fact.get('key')!r}"
            )
        # string 截断保留前 9986 + "...[truncated]" (14 chars) = 10000
        marker = "...[truncated]"
        keep = _MAX_VALUE_CHARS - len(marker)
        value = value[:keep] + marker
        logger.warning(
            "_upsert_fact: value 长度 > %d 字符 → 截断 paper_id=%s key=%s",
            _MAX_VALUE_CHARS, paper_id, fact.get("key"),
        )

    # confidence 入参防御性 warn（v0a-warn-only）：
    # 当前 _upsert_fact 不读 fact["confidence"]，desired_confidence 完全由 source 推
    # （explicit/explicit_user → 1.0；inferred → 0.5）。这里只检测 caller 传入越界
    # / 非数字并 warn，不真 clamp，因为反正后续不读——是纯防御性日志，保护未来如有人
    # 改成读 fact["confidence"] 时能从日志找到历史 caller 误用。
    caller_confidence = fact.get("confidence")
    if caller_confidence is not None:
        try:
            cv = float(caller_confidence)
        except (TypeError, ValueError):
            logger.warning(
                "_upsert_fact: confidence=%r 非数字，忽略 paper_id=%s key=%s",
                caller_confidence, paper_id, fact.get("key"),
            )
        else:
            if not 0.0 <= cv <= 1.0:
                logger.warning(
                    "_upsert_fact: confidence=%s 越界 [0,1] paper_id=%s key=%s "
                    "（当前 desired_confidence 由 source 推，此值会被忽略）",
                    cv, paper_id, fact.get("key"),
                )

    category = fact["category"]
    key = fact["key"]
    source = fact.get("source", "inferred")
    scope = fact.get("scope", "syncable")
    expired_at = _compute_expired_at(key)

    # array merge 路径：并发同 key 写入会经典 read-modify-write race（SELECT 老值 → Python 算
    # combined → UPSERT）—— 先拿 advisory_xact_lock 把同 (paper_id, category, key) 串行化。
    # 事务 commit/rollback 自动释放；hashtext 是 PG 内置 int4 hash，跨 key 几乎不冲突。
    # 首次插入 / string 路径走 UPSERT ON CONFLICT 原子语义，不需要这把锁。
    if value_type == "array":
        lock_key = fact_store.compute_advisory_lock_key({
            "paper_id": paper_id, "category": category, "key": key,
        })
        await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", lock_key)

    # 读旧值（用于 log + array merge 的 Python 侧合并；
    # source_count / confidence 累加由 SQL 自决，不再依赖此读结果）
    old_row = await conn.fetchrow(
        "SELECT value, value_type FROM memory_facts WHERE paper_id=$1 AND category=$2 AND key=$3",
        paper_id, category, key,
    )
    old_value = old_row["value"] if old_row else None

    # array merge 在 Python 侧处理（race 已由上方 advisory_xact_lock 串行化）
    if value_type == "array" and old_row and old_row["value_type"] == "array":
        value = fact_store.merge_array_values(old_row["value"], value, max_items=20)
        # PR #137 P2 fix: merge 后再次校验
        # 漏洞场景：旧 9KB + 新 5KB 各自单独过入参 check，合并后 ~14KB 绕过 10KB 上限
        # 与入参 array 超限保持一致的拒绝语义（不截断 JSON 结构）
        if len(value) > _MAX_VALUE_CHARS:
            raise ValueError(
                f"merged array value too large ({len(value)} chars, max {_MAX_VALUE_CHARS}): "
                f"category={category!r} key={key!r}"
            )

    # desired_confidence：caller 的"意图值"，交给 SQL 决定如何累加
    #   - source=explicit_user / explicit → 强制 1.0（无论是否首次写入）
    #   - source=inferred → 0.5 表"首次默认"，累加由 SQL 内 CASE 算
    # 这样消除了 Python-side read-then-write race：并发时 source_count 不会丢累加
    desired_confidence = 1.0 if source in ("explicit_user", "explicit") else 0.5

    # [M3-T0] UPSERT 用 fact_store SQL 模板 + memory_facts 业务专属 update_clause
    # 占位符顺序（按 _MEMORY_FACTS_CONFIG.unique_key_columns + value_columns）:
    #   $1 paper_id   $2 category    $3 key
    #   $4 value      $5 value_type  $6 confidence  $7 source     $8 source_count
    #   $9 scope      $10 origin_site_id   $11 sync_status   $12 expired_at
    # update_clause 引用 EXCLUDED.col 或 memory_facts.col；EXCLUDED.* 取首次插入的 $N 值
    update_clause = """    value = EXCLUDED.value,
    value_type = EXCLUDED.value_type,
    -- explicit 强制覆盖为 1.0；inferred 累加（PG 内 atomic，无 race）
    confidence = CASE
        WHEN EXCLUDED.confidence = 1.0 THEN 1.0
        ELSE LEAST(memory_facts.confidence + 0.1, 0.9)
    END,
    source = EXCLUDED.source,
    -- 永远累加，由 SQL 内 atomic + 1，不依赖 Python 侧 SELECT 结果
    source_count = memory_facts.source_count + 1,
    scope = EXCLUDED.scope,
    sync_status = 'pending',
    sync_version = memory_facts.sync_version + 1,
    expired_at = EXCLUDED.expired_at,
    updated_at = NOW()"""
    upsert_sql = fact_store.build_upsert_sql(_MEMORY_FACTS_CONFIG, update_clause)
    await conn.execute(
        upsert_sql,
        paper_id, category, key,            # $1-$3 unique_keys
        value, value_type,                  # $4-$5
        desired_confidence,                 # $6
        source,                             # $7
        1,                                  # $8 source_count（首次插入 = 1）
        scope,                              # $9
        site_id or None,                    # $10 origin_site_id
        "pending",                          # $11 sync_status
        expired_at,                         # $12
    )

    # 记录变更日志（fact_store SQL 模板）
    action = fact_store.infer_action(bool(old_row), value_type)
    log_sql = fact_store.build_log_sql(_MEMORY_FACTS_CONFIG)
    await conn.execute(
        log_sql,
        paper_id, category, key,            # $1-$3 unique_keys
        action,                             # $4
        old_value, value,                   # $5-$6 old/new
        "session_end", conversation_id,     # $7-$8 trigger/conversation_id
    )


# ── 带重试的 UPSERT（方案 B：仅连接级错误重试） ──────────


async def _upsert_fact_with_retry(
    pool,
    paper_id: str,
    fact: dict,
    conversation_id: str,
    site_id: str = "",
    *,
    max_attempts: int | None = None,
    base_delay: float | None = None,
) -> bool:
    """方案 B 包装 _upsert_fact：仅在连接级异常时 exponential backoff 重试。

    Args:
        max_attempts, base_delay: 不传则读 env var
            MEMORY_WRITER_RETRY_MAX_ATTEMPTS / MEMORY_WRITER_RETRY_BASE_DELAY_SEC，
            否则用模块默认（3 次 / 0.1s）。chaos test 把 max_attempts 调大覆盖更长 pause。

    每次重试重新 acquire 新 conn + 开新 transaction（原 conn 在连接级错误后已废）。
    返回 True 表示成功，False 表示失败（重试耗尽或非可重试异常）。

    NOTE：原 extract_and_save_facts 把"全部 facts 在一个 transaction"作为原子单元，
    但其外层 try/except 已经允许部分成功（一条失败不影响其他），所以拆成
    per-fact transaction 不损失一致性保证，反而能 retry。
    """
    cfg_max, cfg_delay = _retry_config()
    if max_attempts is None:
        max_attempts = cfg_max
    if base_delay is None:
        base_delay = cfg_delay
    last_exc: BaseException | None = None
    for attempt in range(max_attempts):
        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    await _upsert_fact(conn, paper_id, fact, conversation_id, site_id)
            return True
        except _RETRYABLE_EXCEPTIONS as exc:
            last_exc = exc
            if attempt + 1 >= max_attempts:
                break
            delay = base_delay * (2 ** attempt)
            logger.warning(
                "[memory_writer] _upsert_fact 连接错误 paper_id=%s key=%s "
                "attempt=%d/%d 异常=%r → %.2fs 后重试",
                paper_id, fact.get("key"), attempt + 1, max_attempts, exc, delay,
            )
            await asyncio.sleep(delay)
        except Exception as exc:
            # 非可重试异常：log 后直接失败，不重试（IntegrityError / 数据问题等）
            logger.warning(
                "[memory_writer] _upsert_fact 失败（不可重试）paper_id=%s key=%s 异常=%r",
                paper_id, fact.get("key"), exc,
            )
            return False

    logger.warning(
        "[memory_writer] _upsert_fact retry 耗尽 paper_id=%s key=%s attempts=%d 异常=%r",
        paper_id, fact.get("key"), max_attempts, last_exc,
    )
    return False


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
    success = 0
    for fact in facts:
        ok = await _upsert_fact_with_retry(
            pool, paper_id, fact,
            conversation_id=conversation_id, site_id=site_id,
        )
        if ok:
            success += 1
    return success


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

    返回 {"facts_count": int, "facts": [...], "site_id": str}
    NOTE：facts_count 是**真实写入成功数**（去掉 retry 耗尽 / 不可重试失败的），
    不是提取数。facts 字段是提取出的全部（未去 retry 失败的），caller 想精确
    匹配应以 facts_count 为准。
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

    # UPSERT 写入（带 retry，每 fact 独立 transaction）
    saved = 0
    for fact in all_facts:
        ok = await _upsert_fact_with_retry(
            pool, paper_id, fact, conversation_id, effective_site_id,
        )
        if ok:
            saved += 1

    logger.info(
        "extract_and_save_facts: paper_id=%s conv=%s site_id=%s facts=%d saved=%d",
        paper_id, conversation_id, effective_site_id or "-", len(all_facts), saved,
    )
    return {"facts_count": saved, "facts": all_facts, "site_id": effective_site_id}
