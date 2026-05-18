# 阶段二：记忆系统 v2（修订版）

> 基于 v9 阶段二方案的全面 review，修正 8 个设计问题后的完整方案
> 预估工期：2.5-3 周（纯规则版，LLM 辅助提取延后）
> 最后更新：2026-04-03

---

## 与 v9 原方案的差异摘要

| # | 问题 | v9 原方案 | v2 修订 |
|---|------|----------|---------|
| 1 | Session 概念混乱 | 未定义用哪个 session | 统一用 conversation_id；不再把 api-server-memory 的 session_id 作为 LangGraph 内部主键（外部 REST 仍保留） |
| 2 | key 命名与常量矛盾 | `played_{game_name}` 动态 key + 常量枚举 | 固定 key + JSON array value（`played_games: ["CS2","APEX"]`）|
| 3 | 单值 UNIQUE 约束 | 每 key 只存一个值 | value 统一支持 JSON，UPSERT 时 merge 而非覆盖 |
| 4 | confidence 只涨不跌 | +0.1/次，无衰减 | 读取时加时间衰减因子，DB 值不改 |
| 5 | intake 链路依赖远端 API | 只提到改 memory.get | 同时重构 intake，直接调本地 memory 模块 |
| 6 | 画像触发条件不精确 | "变更超过 5 条" | 用 fact_count 差值精确判断 |
| 7 | conversation_messages 无清理 | 未提及 | 提炼完成后保留 30 天，超期归档 |
| 8 | memory.save_action 冗余 | 保留 | 砍掉，conversation_messages 已包含所有信息 |
| 新增 | Session 生命周期管理 | 无 | 新增 session_manager.py（超时 + 客户端 close）|
| 新增 | Redis 缓存层 | 风险表提及但未设计 | 新增 memory_cache.py，接 Dify Redis |
| 新增 | LLM 提取 | 一步到位 | 延后，纯规则先行，预留接口 |

---

## 部署前提

每家网吧独立部署一套 langgraph-server + PostgreSQL + Redis + Ollama。用户入口为 site_id + machine_id。各店数据物理隔离，本地 DB 里只有本店数据。云端平台尚未搭建，但数据模型需为未来同步预留字段。

---

## 2.1 数据模型设计

### 事实表 memory_facts（核心表）

```sql
CREATE TABLE memory_facts (
    id             BIGSERIAL PRIMARY KEY,
    user_id        VARCHAR(64)  NOT NULL,       -- paper_id（全局唯一用户标识）
    category       VARCHAR(32)  NOT NULL,       -- food / game / seat / social / spending / style
    key            VARCHAR(128) NOT NULL,       -- 固定枚举 key，见下方规范
    value          TEXT         NOT NULL,       -- 单值字符串 或 JSON 数组（如 '["CS2","APEX"]'）
    value_type     VARCHAR(8)   NOT NULL DEFAULT 'string',  -- string / array
    confidence     REAL         NOT NULL DEFAULT 0.5,
    source         VARCHAR(16)  NOT NULL DEFAULT 'inferred',  -- explicit / inferred
    source_count   INT          NOT NULL DEFAULT 1,           -- 归纳自几次行为
    scope          VARCHAR(16)  NOT NULL DEFAULT 'local',     -- local / syncable / global
    sync_status    VARCHAR(16)  NOT NULL DEFAULT 'pending',   -- pending / synced / conflict
    sync_version   BIGINT       NOT NULL DEFAULT 0,           -- 乐观锁版本号
    origin_site_id VARCHAR(64),                -- 产生这条记录的网吧 site_id
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    expired_at     TIMESTAMPTZ,                -- 过期时间，NULL 表示不过期
    UNIQUE(user_id, category, key)
);

CREATE INDEX idx_facts_user ON memory_facts(user_id);
CREATE INDEX idx_facts_sync ON memory_facts(sync_status) WHERE sync_status = 'pending';
CREATE INDEX idx_facts_expire ON memory_facts(expired_at) WHERE expired_at IS NOT NULL;
```

**与 v9 的差异：** 新增 `value_type` 字段，支持 JSON 数组值。新增 `idx_facts_expire` 索引。

### 画像表 memory_profiles

```sql
CREATE TABLE memory_profiles (
    user_id        VARCHAR(64) PRIMARY KEY,
    local_profile  TEXT,                        -- 本地画像（基于本店 facts 生成）
    global_profile TEXT,                        -- 全局画像（未来从云端拉取，现在为空）
    generated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    fact_count     INT         NOT NULL DEFAULT 0,  -- 生成画像时的 facts 行数快照
    sync_version   BIGINT      NOT NULL DEFAULT 0
);
```

### 事实变更日志 memory_fact_log

```sql
CREATE TABLE memory_fact_log (
    id          BIGSERIAL PRIMARY KEY,
    user_id     VARCHAR(64) NOT NULL,
    action      VARCHAR(16) NOT NULL,           -- create / update / merge / expire
    category    VARCHAR(32),
    key         VARCHAR(128),
    old_value   TEXT,
    new_value   TEXT,
    trigger     VARCHAR(32),                    -- session_end / explicit_update / decay_job
    conversation_id VARCHAR(64),                -- 关联的 conversation_id（替代 v9 的 session_id）
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_fact_log_user ON memory_fact_log(user_id, created_at DESC);
```

**与 v9 的差异：** `session_id` 改为 `conversation_id`；action 新增 `merge` 类型（数组合并）。

---

## 2.2 Key 命名规范（固定枚举）

**核心原则：key 是固定的、可枚举的，value 承载变化。**

```python
# memory_keys.py — 所有合法 key 的常量定义

from enum import Enum

class MemoryKey(str, Enum):
    # food 类
    FAVORITE_DRINKS   = "favorite_drinks"     # array: ["可乐", "雪碧"]
    FAVORITE_SNACKS   = "favorite_snacks"     # array: ["炸鸡", "薯片"]
    DISLIKE_FOODS     = "dislike_foods"        # array: ["芥末", "香菜"]
    LAST_ORDER        = "last_order"           # string: "可乐+炸鸡"

    # game 类
    MAIN_GAME         = "main_game"           # string: "CS2"
    PLAYED_GAMES      = "played_games"        # array: ["CS2", "APEX", "VALORANT"]
    PREFERRED_GENRE   = "preferred_genre"     # string: "FPS"

    # seat 类
    PREFERRED_SEAT    = "preferred_seat"      # string: "A12"
    PREFERRED_ZONE    = "preferred_zone"      # string: "竞技区"

    # spending 类
    LAST_BALANCE      = "last_balance"        # string: "50.00"
    MEMBERSHIP_TIER   = "membership_tier"     # string: "黄金会员"

    # social 类
    FREQUENT_PARTNERS = "frequent_partners"   # array: ["paper_id_1", "paper_id_2"]
    AVG_GROUP_SIZE    = "avg_group_size"       # string: "3"

    # style 类
    PREFERRED_TIME    = "preferred_time"      # string: "evening" / "overnight" / "afternoon"
    SESSION_FREQUENCY = "session_frequency"   # string: "weekly" / "daily"
    VISIT_COUNT       = "visit_count"         # string: "15"（本店累计来访次数）
```

**与 v9 的差异：** 消灭了 `played_{game_name}` 这类动态 key，改为 `played_games` + JSON array。所有 key 可枚举。

### value_type 与 UPSERT 策略

| value_type | UPSERT 行为 | 示例 |
|-----------|-------------|------|
| string | 新值直接覆盖旧值 | `last_order: "可乐+炸鸡"` → `"雪碧+薯片"` |
| array | 新值 merge 进旧数组，去重，保留最近 N 项 | `played_games: ["CS2"]` → `["CS2","APEX"]` |

### scope 自动判断规则

| category | 默认 scope | 原因 |
|----------|-----------|------|
| seat / social | local | 座位布局和社交关系跟店绑定 |
| food / game / spending / style | syncable | 口味和偏好跨店有效 |

### expired_at 自动赋值规则

| key 特征 | expired_at | 原因 |
|----------|-----------|------|
| `last_` 前缀（last_order, last_balance） | NOW() + 对应天数 | 事实性数据短期有效 |
| `favorite_` / `main_` / `preferred_` / `dislike_` | NULL（不过期） | 偏好性数据长期有效 |
| `played_games` | NULL（不过期） | 游戏经历长期有效 |
| `visit_count` / `session_frequency` | NULL（不过期） | 累计统计长期有效 |

具体过期天数：

| key | expired_at |
|-----|-----------|
| last_order | NOW() + 30天 |
| last_balance | NOW() + 7天 |

---

## 2.3 Session 生命周期管理（新增模块）

**v9 未涉及，v2 新增。** 解决"什么时候触发记忆提炼"的问题。

### session_manager.py

```python
"""
Session 生命周期管理器

职责：
1. 跟踪活跃 session（conversation_id → last_active_at）
2. 客户端 close 时主动触发记忆提炼
3. 超时（可配置，默认 15 分钟）自动触发记忆提炼
4. 防止重复提炼（flush_status 标记）
"""

import asyncio
from datetime import datetime, timedelta
from config import SESSION_TIMEOUT_MINUTES  # 默认 15

# 活跃 session 追踪（内存 dict，重启后从 DB 恢复）
# key: conversation_id, value: {"user_id": str, "last_active_at": datetime, "flushed": bool}
_active_sessions: dict[str, dict] = {}


async def touch_session(conversation_id: str, user_id: str):
    """每次请求时调用，刷新 session 活跃时间"""
    _active_sessions[conversation_id] = {
        "user_id": user_id,
        "last_active_at": datetime.now(),
        "flushed": False,
    }


async def close_session(conversation_id: str):
    """客户端主动关闭时调用（桌面软件/桌宠退出）"""
    session = _active_sessions.get(conversation_id)
    if session and not session["flushed"]:
        await _flush_session(conversation_id, session["user_id"], trigger="client_close")
        session["flushed"] = True


async def start_timeout_scanner():
    """启动后台扫描任务，每 60 秒检查一次超时 session"""
    while True:
        await asyncio.sleep(60)
        now = datetime.now()
        cutoff = now - timedelta(minutes=SESSION_TIMEOUT_MINUTES)

        expired = [
            (cid, s) for cid, s in _active_sessions.items()
            if s["last_active_at"] < cutoff and not s["flushed"]
        ]

        for cid, session in expired:
            await _flush_session(cid, session["user_id"], trigger="timeout")
            session["flushed"] = True

        # 清理已 flush 且超过 1 小时的 session（释放内存）
        stale_cutoff = now - timedelta(hours=1)
        stale_keys = [
            cid for cid, s in _active_sessions.items()
            if s["flushed"] and s["last_active_at"] < stale_cutoff
        ]
        for cid in stale_keys:
            del _active_sessions[cid]


async def _flush_session(conversation_id: str, user_id: str, trigger: str):
    """触发记忆提炼（调用 memory_writer）"""
    from memory_writer import extract_and_save_facts
    await extract_and_save_facts(conversation_id, user_id, trigger)
```

### 触发时机总结

| 触发方式 | 入口 | 说明 |
|---------|------|------|
| 客户端关闭 | `POST /v1/session/{conversation_id}/close` | 桌面软件/桌宠退出时调用 |
| 对话超时 | `start_timeout_scanner()` 后台任务 | 15 分钟无消息自动触发 |
| 手动触发 | `POST /v1/session/{conversation_id}/flush` | 管理后台/调试用 |

### config.py 新增配置

```python
SESSION_TIMEOUT_MINUTES = int(os.getenv("SESSION_TIMEOUT_MINUTES", "15"))
```

---

## 2.4 记忆写入（事实采集）

### memory_writer.py

**写入时机：** Session 结束时（close 或 timeout）批量处理，不在每轮对话后触发。

**采集流程（纯规则版，LLM 辅助预留接口）：**

```
Session 结束（close / timeout）
  → 从 conversation_messages 取本次 conversation_id 的所有消息
  → Step 1: 结构化提取（从 tool_calls 字段）
  → Step 2: 正则提取（从用户消息文本）
  → Step 3: [预留] LLM 辅助提取（当前不实现）
  → 去重 + 合并
  → UPSERT 到 memory_facts
  → 记录 memory_fact_log
  → 清除 Redis 缓存（该用户）
```

### Step 1: 从 tool_calls 结构化提取

```python
# memory_writer.py

from memory_keys import MemoryKey

# tool 调用 → fact 的映射规则
TOOL_EXTRACTION_RULES = {
    "billing.balance": [
        {"category": "spending", "key": MemoryKey.LAST_BALANCE,
         "value_path": "balance", "scope": "local",
         "value_type": "string"},
    ],
    "food.order": [
        {"category": "food", "key": MemoryKey.LAST_ORDER,
         "value_path": "order_summary", "scope": "syncable",
         "value_type": "string"},
    ],
    "food.menu": [
        # 菜单查询不产生 fact（只是浏览，不是偏好表达）
    ],
    "fault.report": [
        # 报修记录不写入记忆（属于事件日志，非用户偏好）
    ],
}


async def extract_from_tool_calls(messages: list[dict]) -> list[dict]:
    """从消息的 tools_called 字段提取 facts"""
    facts = []
    for msg in messages:
        if not msg.get("tools_called"):
            continue
        for tool_call in msg["tools_called"]:
            tool_name = tool_call.get("name", "")
            rules = TOOL_EXTRACTION_RULES.get(tool_name, [])
            for rule in rules:
                value = _extract_value(tool_call.get("result", {}), rule["value_path"])
                if value:
                    facts.append({
                        "category": rule["category"],
                        "key": rule["key"],
                        "value": value,
                        "value_type": rule["value_type"],
                        "source": "inferred",
                        "scope": rule["scope"],
                    })
    return facts
```

### Step 2: 从用户文本正则提取

```python
import re

# 正则模式（复用 conversation_store.py 的模式，扩展为 fact 格式）
TEXT_PATTERNS = [
    # 游戏偏好
    {
        "pattern": re.compile(
            r"(我[在玩打]|最近在[玩打]|一直[玩打]|喜欢[玩打])\s*"
            r"(英雄联盟|LOL|CS2|CSGO|APEX|VALORANT|PUBG|绝地求生|永劫无间|原神|DNF)",
            re.IGNORECASE
        ),
        "group": 2,
        "category": "game",
        "key": MemoryKey.PLAYED_GAMES,
        "value_type": "array",        # 追加到数组
        "source": "explicit",
        "scope": "syncable",
    },
    # 饮食偏好 - 喜欢
    {
        "pattern": re.compile(
            r"(我要|来[一杯份个瓶]|给我|喜欢喝?|想[喝吃])\s*"
            r"(可乐|雪碧|红牛|奶茶|咖啡|矿泉水|炸鸡|薯片|泡面|鸡排|热狗)"
        ),
        "group": 2,
        "category": "food",
        "key_fn": lambda match: MemoryKey.FAVORITE_DRINKS
                  if match in ("可乐", "雪碧", "红牛", "奶茶", "咖啡", "矿泉水")
                  else MemoryKey.FAVORITE_SNACKS,
        "value_type": "array",
        "source": "explicit",
        "scope": "syncable",
    },
    # 饮食偏好 - 不喜欢
    {
        "pattern": re.compile(
            r"(不[要喝吃想]|别给我|不喜欢|讨厌)\s*"
            r"(可乐|雪碧|红牛|奶茶|咖啡|炸鸡|薯片|泡面)"
        ),
        "group": 2,
        "category": "food",
        "key": MemoryKey.DISLIKE_FOODS,
        "value_type": "array",
        "source": "explicit",
        "scope": "syncable",
    },
    # 时间偏好
    {
        "pattern": re.compile(r"(通宵|包夜|过夜)"),
        "group": 0,
        "category": "style",
        "key": MemoryKey.PREFERRED_TIME,
        "value": "overnight",         # 固定值映射
        "value_type": "string",
        "source": "inferred",
        "scope": "syncable",
    },
    # 座位偏好
    {
        "pattern": re.compile(r"(老位置|还是|老地方|坐)\s*([A-Z]\d{1,3})"),
        "group": 2,
        "category": "seat",
        "key": MemoryKey.PREFERRED_SEAT,
        "value_type": "string",
        "source": "explicit",
        "scope": "local",
    },
]
```

### Step 3: LLM 辅助提取（预留接口，暂不实现）

```python
async def extract_from_llm(messages: list[dict]) -> list[dict]:
    """
    [预留] 用 LLM 从对话中提取隐式偏好

    触发条件（未来实现时）：
    - 本次对话超过 5 轮
    - Step 1 + Step 2 提取的 facts 少于 2 条
    - 用户消息中有"喜欢""讨厌""习惯""总是"等偏好信号词

    预计 prompt：
    给定用户对话记录，提取用户的偏好事实，输出 JSON 数组。
    每条 fact 包含 category, key, value, source="inferred"。
    只输出有明确依据的偏好，不要推测。
    """
    return []  # v2 暂不实现
```

### UPSERT 逻辑（支持 string 和 array 两种 value_type）

```python
async def upsert_fact(pool, user_id: str, fact: dict):
    """
    写入单条 fact，支持两种模式：
    - string: 新值覆盖旧值
    - array: 新值 merge 进旧数组（去重，上限 20 项）
    """
    category = fact["category"]
    key = fact["key"]
    value = fact["value"]
    value_type = fact.get("value_type", "string")
    source = fact.get("source", "inferred")
    scope = fact.get("scope", "syncable")
    expired_at = _compute_expired_at(key)

    if source == "explicit":
        # 用户显式表达
        if value_type == "array":
            # 显式表达的数组值：merge 进旧数组
            await pool.execute("""
                INSERT INTO memory_facts
                    (user_id, category, key, value, value_type, confidence, source, scope,
                     origin_site_id, sync_status, expired_at)
                VALUES ($1, $2, $3, $4, 'array', 1.0, 'explicit', $5, $6, 'pending', $7)
                ON CONFLICT (user_id, category, key) DO UPDATE SET
                    value = _merge_json_array(memory_facts.value, $4, 20),
                    confidence = 1.0,
                    source = 'explicit',
                    value_type = 'array',
                    scope = $5,
                    sync_status = 'pending',
                    sync_version = memory_facts.sync_version + 1,
                    expired_at = $7,              -- [FIX-P1] 刷新过期时间
                    updated_at = NOW()
            """, user_id, category, key, value, scope, SITE_ID, expired_at)
        else:
            # 显式表达的单值：直接覆盖
            await pool.execute("""
                INSERT INTO memory_facts
                    (user_id, category, key, value, value_type, confidence, source, scope,
                     origin_site_id, sync_status, expired_at)
                VALUES ($1, $2, $3, $4, 'string', 1.0, 'explicit', $5, $6, 'pending', $7)
                ON CONFLICT (user_id, category, key) DO UPDATE SET
                    value = $4,
                    confidence = 1.0,
                    source = 'explicit',
                    value_type = 'string',
                    scope = $5,
                    sync_status = 'pending',
                    sync_version = memory_facts.sync_version + 1,
                    expired_at = $7,              -- [FIX-P1] 刷新过期时间
                    updated_at = NOW()
            """, user_id, category, key, value, scope, SITE_ID, expired_at)

    else:
        # 行为推断
        if value_type == "array":
            await pool.execute("""
                INSERT INTO memory_facts
                    (user_id, category, key, value, value_type, confidence, source, scope,
                     origin_site_id, sync_status, expired_at)
                VALUES ($1, $2, $3, $4, 'array', 0.5, 'inferred', $5, $6, 'pending', $7)
                ON CONFLICT (user_id, category, key) DO UPDATE SET
                    value = _merge_json_array(memory_facts.value, $4, 20),
                    confidence = LEAST(memory_facts.confidence + 0.1, 0.9),
                    source_count = memory_facts.source_count + 1,
                    value_type = 'array',
                    scope = $5,
                    sync_status = 'pending',
                    sync_version = memory_facts.sync_version + 1,
                    expired_at = $7,              -- [FIX-P1] 刷新过期时间
                    updated_at = NOW()
            """, user_id, category, key, value, scope, SITE_ID, expired_at)
        else:
            await pool.execute("""
                INSERT INTO memory_facts
                    (user_id, category, key, value, value_type, confidence, source, scope,
                     origin_site_id, sync_status, expired_at)
                VALUES ($1, $2, $3, $4, 'string', 0.5, 'inferred', $5, $6, 'pending', $7)
                ON CONFLICT (user_id, category, key) DO UPDATE SET
                    value = $4,
                    confidence = LEAST(memory_facts.confidence + 0.1, 0.9),
                    source_count = memory_facts.source_count + 1,
                    value_type = 'string',
                    scope = $5,
                    sync_status = 'pending',
                    sync_version = memory_facts.sync_version + 1,
                    expired_at = $7,              -- [FIX-P1] 刷新过期时间
                    updated_at = NOW()
            """, user_id, category, key, value, scope, SITE_ID, expired_at)


def _compute_expired_at(key: str):
    """根据 key 前缀计算过期时间，返回 Python datetime 对象（或 None）"""
    from datetime import timezone, timedelta
    now = datetime.now(tz=timezone.utc)
    if key == MemoryKey.LAST_ORDER:
        return now + timedelta(days=30)
    elif key == MemoryKey.LAST_BALANCE:
        return now + timedelta(days=7)
    else:
        return None  # 不过期


# PostgreSQL 辅助函数（migration 时创建）
CREATE_MERGE_FUNCTION = """
CREATE OR REPLACE FUNCTION _merge_json_array(
    old_val TEXT,
    new_val TEXT,
    max_items INT DEFAULT 20
) RETURNS TEXT AS $$
DECLARE
    old_arr JSONB;
    new_arr JSONB;
    merged JSONB;
BEGIN
    -- 解析旧值
    BEGIN
        old_arr := old_val::JSONB;
        IF jsonb_typeof(old_arr) != 'array' THEN
            old_arr := jsonb_build_array(old_val);
        END IF;
    EXCEPTION WHEN OTHERS THEN
        old_arr := jsonb_build_array(old_val);
    END;

    -- 解析新值
    BEGIN
        new_arr := new_val::JSONB;
        IF jsonb_typeof(new_arr) != 'array' THEN
            new_arr := jsonb_build_array(new_val);
        END IF;
    EXCEPTION WHEN OTHERS THEN
        new_arr := jsonb_build_array(new_val);
    END;

    -- 合并去重，新值在前，旧值去掉已在新值中出现的元素后追加
    -- [FIX-P2] 不用 UNION+DISTINCT，保证新值优先的顺序
    SELECT jsonb_agg(elem ORDER BY ord)
    INTO merged
    FROM (
        -- 新值：赋 0 起始序号，优先排在前面
        SELECT elem, ordinality - 1 AS ord
        FROM jsonb_array_elements(new_arr) WITH ORDINALITY AS t(elem, ordinality)
        UNION ALL
        -- 旧值中不在新值里的元素，追加在后面
        SELECT elem, jsonb_array_length(new_arr) + ordinality - 1 AS ord
        FROM jsonb_array_elements(old_arr) WITH ORDINALITY AS t(elem, ordinality)
        WHERE NOT (new_arr @> jsonb_build_array(elem))
    ) sub;

    -- 限制数量（保留最新的 max_items 项，即排在最前面的）
    IF jsonb_array_length(merged) > max_items THEN
        SELECT jsonb_agg(elem)
        INTO merged
        FROM (
            SELECT elem FROM jsonb_array_elements(merged) AS elem
            LIMIT max_items
        ) sub;
    END IF;

    RETURN merged::TEXT;
END;
$$ LANGUAGE plpgsql IMMUTABLE;
"""
```

### 完整提炼流程

```python
async def extract_and_save_facts(
    conversation_id: str,
    user_id: str,
    trigger: str  # "client_close" / "timeout" / "manual"
):
    """Session 结束时的完整记忆提炼流程"""
    pool = await get_pool()

    # 1. 取本次会话的所有消息
    messages = await pool.fetch("""
        SELECT role, content, intent, tools_called, metadata, created_at
        FROM conversation_messages
        WHERE conversation_id = $1
        ORDER BY created_at ASC
    """, conversation_id)

    if not messages:
        return

    # 2. 三步提取
    facts_from_tools = await extract_from_tool_calls(messages)
    facts_from_text = await extract_from_text_patterns(messages)
    facts_from_llm = await extract_from_llm(messages)  # 当前返回空列表

    # 3. 合并去重（同 category+key 的 fact 合并，explicit 优先于 inferred）
    all_facts = deduplicate_facts(facts_from_tools + facts_from_text + facts_from_llm)

    # 4. 写入 DB
    for fact in all_facts:
        old_value = await get_existing_value(pool, user_id, fact["category"], fact["key"])
        await upsert_fact(pool, user_id, fact)
        # 记录变更日志
        await log_fact_change(
            pool, user_id, fact,
            old_value=old_value,
            trigger=trigger,
            conversation_id=conversation_id,
        )

    # 5. 更新 visit_count
    await pool.execute("""
        INSERT INTO memory_facts
            (user_id, category, key, value, value_type, confidence, source, scope, origin_site_id)
        VALUES ($1, 'style', $2, '1', 'string', 1.0, 'inferred', 'local', $3)
        ON CONFLICT (user_id, category, key) DO UPDATE SET
            value = (memory_facts.value::INT + 1)::TEXT,
            updated_at = NOW()
    """, user_id, MemoryKey.VISIT_COUNT, SITE_ID)

    # 6. 清除该用户的 Redis 缓存
    from memory_cache import invalidate_user_cache
    await invalidate_user_cache(user_id)
```

---

## 2.5 记忆读取（intake 上下文注入）

### 读取链路改造

**v9 原方案：** intake → user.init（调 api-server-memory）→ 拿 session_id + user_memory
**v2 修订：** intake → memory_cache.get_user_memory()（直查本地 DB/Redis）

```python
# nodes/intake.py 改造后的记忆加载部分

from memory_cache import get_user_memory
from session_manager import touch_session

async def intake_node(state: AgentState) -> dict:
    # ... 现有的上下文解析逻辑不变 ...

    paper_id = state.get("paper_id", "")
    conversation_id = state.get("conversation_id", "")

    # 刷新 session 活跃时间
    if conversation_id and paper_id:
        await touch_session(conversation_id, paper_id)

    # 加载用户记忆（走 Redis 缓存 → DB 兜底）
    if paper_id:
        user_memory = await get_user_memory(paper_id)
        return {"user_memory": user_memory}

    return {"user_memory": ""}
```

### memory_cache.py

```python
"""
记忆缓存层

读取链路：Redis → memory_profiles → memory_facts（现场拼装）
写入时清除缓存，下次读取自动重建
"""

import json
import aioredis
from datetime import datetime
from config import REDIS_URL

PROFILE_CACHE_TTL = 86400       # 画像缓存 24 小时
FACTS_SUMMARY_CACHE_TTL = 7200  # facts 摘要缓存 2 小时

_redis = None

async def get_redis():
    global _redis
    if _redis is None:
        _redis = await aioredis.from_url(REDIS_URL, decode_responses=True)
    return _redis


async def get_user_memory(user_id: str) -> str:
    """intake 节点调用的唯一入口"""
    redis = await get_redis()

    # 1. 查 Redis 缓存
    cached = await redis.get(f"memory:profile:{user_id}")
    if cached:
        return cached

    pool = await get_pool()

    # 2. 查 memory_profiles 表
    row = await pool.fetchrow(
        "SELECT local_profile, global_profile FROM memory_profiles WHERE user_id = $1",
        user_id
    )

    if row and row["local_profile"]:
        result = f"【本店记忆】{row['local_profile']}"
        if row.get("global_profile"):
            result += f"\n【全局画像】{row['global_profile']}"
        await redis.setex(f"memory:profile:{user_id}", PROFILE_CACHE_TTL, result)
        return result

    # 3. 画像不存在 → 从 facts 现场拼装
    facts = await pool.fetch("""
        SELECT category, key, value, value_type, confidence, source, updated_at
        FROM memory_facts
        WHERE user_id = $1 AND (expired_at IS NULL OR expired_at > NOW())
        ORDER BY confidence DESC, updated_at DESC
        LIMIT 20
    """, user_id)

    if facts:
        summary = _format_facts_as_memory(facts)
        await redis.setex(f"memory:profile:{user_id}", FACTS_SUMMARY_CACHE_TTL, summary)
        return summary

    return ""


def _format_facts_as_memory(facts: list) -> str:
    """将原始 facts 格式化为自然语言记忆摘要"""
    from datetime import timezone
    now = datetime.now(tz=timezone.utc)  # [FIX-P1] 使用 aware datetime，与 TIMESTAMPTZ 匹配
    lines = []

    for fact in facts:
        # 时间衰减：读取时计算有效 confidence
        # fact["updated_at"] 来自 PG TIMESTAMPTZ，asyncpg 返回 aware datetime
        days_since = (now - fact["updated_at"]).days
        decay = max(0.0, 1.0 - days_since / 180)  # 180 天线性衰减
        effective_conf = fact["confidence"] * decay

        if effective_conf < 0.3:
            continue  # 过低的跳过

        value = fact["value"]
        if fact["value_type"] == "array":
            try:
                arr = json.loads(value)
                value = "、".join(arr[:5])  # 最多展示 5 项
            except (json.JSONDecodeError, TypeError):
                pass

        qualifier = "" if effective_conf >= 0.7 else "可能"
        lines.append(f"{qualifier}{_category_label(fact['category'])}：{value}")

    return "【本店记忆】" + "；".join(lines) if lines else ""


def _category_label(category: str) -> str:
    return {
        "food": "饮食偏好",
        "game": "游戏偏好",
        "seat": "座位习惯",
        "spending": "消费情况",
        "social": "社交特征",
        "style": "行为习惯",
    }.get(category, category)


async def invalidate_user_cache(user_id: str):
    """记忆写入后清除缓存"""
    redis = await get_redis()
    await redis.delete(f"memory:profile:{user_id}")
```

**与 v9 的关键差异：**

1. **时间衰减在读取时计算**，不修改 DB。`effective_confidence = confidence * decay_factor`，180 天线性衰减到 0。低于 0.3 的 fact 不展示。
2. **intake 直调 memory_cache**，不经过 tool 注册表，减少一次间接调用。
3. **三级降级**：Redis → memory_profiles → facts 现场拼装。

---

## 2.6 画像生成（定时任务）

与 v9 基本一致，触发条件更精确。

### 触发条件

```python
async def should_regenerate_profile(pool, user_id: str) -> bool:
    """判断是否需要重新生成画像"""
    from datetime import timezone
    # 查当前 facts 数量（包括 updated_at 最新时间）
    row = await pool.fetchrow("""
        SELECT COUNT(*) AS cnt, MAX(updated_at) AS last_updated
        FROM memory_facts
        WHERE user_id = $1 AND (expired_at IS NULL OR expired_at > NOW())
    """, user_id)
    current_count = row["cnt"] if row else 0
    last_fact_updated = row["last_updated"] if row else None

    # 查上次生成时的 fact_count 和 generated_at
    profile = await pool.fetchrow(
        "SELECT fact_count, generated_at FROM memory_profiles WHERE user_id = $1",
        user_id
    )
    if not profile:
        return current_count >= 3  # 新用户攒够 3 条就生成

    now = datetime.now(tz=timezone.utc)  # [FIX-P1] aware datetime
    delta = current_count - profile["fact_count"]
    days_since = (now - profile["generated_at"]).days  # [FIX-P1] 两侧均为 aware

    # [FIX-P1] 同时检测 fact 内容是否在画像生成后有更新（行数不变但值变了）
    content_updated = (
        last_fact_updated is not None
        and last_fact_updated > profile["generated_at"]
        and delta == 0  # 仅行数未变但内容有更新时才依赖此条件
    )

    return delta >= 5 or days_since >= 7 or content_updated
```

### 生成方式

与 v9 一致：LLM 压缩总结，≤150 字自然语言画像。优先 DeepSeek 云端，不可用时 Ollama 兜底。

### 定时任务

```python
async def profile_generation_job():
    """每小时运行一次，检查所有活跃用户的画像是否需要更新"""
    pool = await get_pool()

    # 查最近 7 天有 fact 更新的用户
    users = await pool.fetch("""
        SELECT DISTINCT user_id FROM memory_facts
        WHERE updated_at > NOW() - INTERVAL '7 days'
    """)

    for row in users:
        user_id = row["user_id"]
        if await should_regenerate_profile(pool, user_id):
            await generate_profile(pool, user_id)
            # 生成后清 Redis 缓存
            await invalidate_user_cache(user_id)
```

---

## 2.7 记忆冲突仲裁

与 v9 一致（本地独立部署场景简单），补充 array 类型的合并规则：

| 场景 | 处理方式 |
|------|---------|
| explicit 覆盖 inferred（string） | 新值直接覆盖，confidence = 1.0 |
| explicit + array | merge 进数组，confidence = 1.0 |
| inferred 累加（string） | 覆盖，confidence += 0.1（上限 0.9）|
| inferred + array | merge 进数组，confidence += 0.1 |

**未来云端冲突仲裁（现在不实现）：** 同 v9。

---

## 2.8 API 接口

| 端点 | 方法 | 说明 | 变化 |
|------|------|------|------|
| `/v1/memory/{user_id}` | GET | 读取用户画像 | 不变 |
| `/v1/memory/{user_id}/facts` | GET | 读取原始 facts | 不变 |
| `/v1/memory/{user_id}/facts` | POST | 手动写入/修正 fact | 不变 |
| `/v1/session/{conversation_id}/close` | POST | 客户端关闭 session，触发记忆提炼 | **新增**（替代 v9 的 flush）|
| `/v1/session/{conversation_id}/flush` | POST | 手动触发记忆提炼（管理/调试用） | 保留 |
| `/v1/memory/sync/pending` | GET | 查询待同步记录（预留） | 不变 |
| `/v1/memory/sync/ack` | POST | 标记已同步（预留） | 不变 |

**砍掉的端点：** 不再需要 `/v1/session/{session_id}/learn`（memory_writer 由 session_manager 自动调用）。

---

## 2.9 conversation_messages 清理策略（新增）

```python
async def cleanup_old_messages():
    """每天凌晨运行，清理 30 天前的对话记录"""
    pool = await get_pool()
    deleted = await pool.execute("""
        DELETE FROM conversation_messages
        WHERE created_at < NOW() - INTERVAL '30 days'
    """)
    # facts 表是长期记忆载体，不清理
    # memory_fact_log 保留 90 天
    await pool.execute("""
        DELETE FROM memory_fact_log
        WHERE created_at < NOW() - INTERVAL '90 days'
    """)
```

---

## 2.10 与现有系统的关系

| 现有模块 | 处理方式 |
|----------|----------|
| conversation_store.learn_from_session() | 提取逻辑（正则模式）迁移到 memory_writer.py，原函数标记废弃 |
| user_profiles 表 | 不再使用，被 memory_facts + memory_profiles 替代 |
| tools/memory.py (memory.get) | 内部实现改为调 memory_cache.get_user_memory()，接口签名不变 |
| tools/memory.py (memory.save_action) | **删除**，conversation_messages 已包含所有需要的信息 |
| tools/user.py (user.init) | 去掉对 api-server-memory 的远端调用，session 创建逻辑移到 session_manager |
| api-server-memory 服务 | **保留**（`api-server/apps/memory`，:8004，PostgreSQL/moii DB），但 LangGraph intake 不再通过 HTTP 读取，而是直接查本地 DB+Redis；服务对外仍提供 REST，供 Dify / 前端使用 |
| profile_learn_log 表 | 被 memory_fact_log 替代 |

---

## 2.11 为云端同步预留的设计

与 v9 一致，补充 array 类型的同步考虑：

```
未来同步流程：
  定时任务（每 N 分钟）
    → SELECT * FROM memory_facts WHERE sync_status = 'pending' AND scope = 'syncable'
    → POST 到云端 /api/sync/upload
    → 云端对 array 类型的 value 做跨店 merge（如多店都报告 played_games，云端合并去重）
    → 云端合并多店数据，生成 global_profile
    → 本地 GET 云端 /api/sync/profile/{user_id}
    → 写入 memory_profiles.global_profile
    → UPDATE memory_facts SET sync_status = 'synced' WHERE ...
```

---

## 2.12 新增文件清单

| 文件 | 职责 | 行数估算 |
|------|------|---------|
| `memory_keys.py` | MemoryKey 枚举 + scope/expired_at 规则 | ~80 |
| `memory_writer.py` | 事实提取（tool_calls + 正则）+ UPSERT + 日志 | ~300 |
| `memory_cache.py` | Redis 缓存层 + 画像读取 + 时间衰减 | ~150 |
| `session_manager.py` | Session 生命周期（touch/close/timeout） | ~100 |
| `memory_profile_gen.py` | 画像生成定时任务 | ~120 |
| `migrations/002_memory_system.sql` | 建表 + 索引 + _merge_json_array 函数 | ~80 |

**改动文件：**

| 文件 | 改动内容 |
|------|---------|
| `nodes/intake.py` | 记忆加载改为调 memory_cache + session touch |
| `nodes/aggregator.py` | 删除 memory.save_action 调用 |
| `tools/memory.py` | memory.get 内部改为查本地 DB，删除 memory.save_action |
| `tools/user.py` | user.init 去掉 api-server-memory 依赖 |
| `config.py` | 新增 REDIS_URL、SESSION_TIMEOUT_MINUTES |
| `main.py` | 启动时注册 session_manager 后台任务 + 画像生成定时任务 |
| `docker-compose.yaml` | api-server-memory 保留（REST 外部仍用），langgraph-server 加 Redis 连接 + 本地 DB 读取 |

---

## 交付物清单

- [ ] migration 脚本：三张表 + _merge_json_array 函数 + 索引
- [ ] memory_keys.py：MemoryKey 枚举 + scope/expired_at 规则
- [ ] session_manager.py：Session 生命周期管理（touch/close/timeout scanner）
- [ ] memory_writer.py：纯规则版事实提取 + UPSERT（预留 LLM 接口）
- [ ] memory_cache.py：Redis 缓存层 + 时间衰减读取
- [ ] memory_profile_gen.py：画像生成定时任务
- [ ] intake.py 改造：直调 memory_cache，不走 tool
- [ ] aggregator.py 改造：移除 memory.save_action 调用
- [ ] tools/memory.py 改造：memory.get 查本地 DB，删除 save_action
- [ ] tools/user.py 改造：去掉 api-server-memory 远端调用（服务本身仍保留）
- [ ] config.py 补充：REDIS_URL、SESSION_TIMEOUT_MINUTES
- [ ] main.py 补充：启动后台任务
- [ ] docker-compose.yaml：保留 api-server-memory（REST 对外），LangGraph 端改为本地 DB+Redis 直读
- [ ] 端到端验证：多次 session 后 facts 正确累积 + 画像自动生成 + Redis 缓存生效
- [ ] [后续优化] LLM 辅助提取实现
- [ ] [后续优化] 商家客情规则引擎（见下方 §2.8）

---

## 2.8 商家客情规则引擎（规划中，待需求明确后实施）

> **目标：** 商家可配置客情关怀规则，用户上机时 Agent 主动推送个性化服务信息。
> **依赖：** 记忆系统 MVP（已完成）+ 商家后台管理界面（待开发）

### 数据模型

```sql
CREATE TABLE care_rules (
    id          SERIAL PRIMARY KEY,
    site_id     VARCHAR(64) NOT NULL,          -- 适用门店
    name        VARCHAR(128) NOT NULL,         -- 规则名称（如"VIP热毛巾"）
    conditions  JSONB NOT NULL,                -- 触发条件（AND 逻辑）
    action_type VARCHAR(32) NOT NULL,          -- greeting_addon / proactive_message / service_reminder
    content     TEXT NOT NULL,                 -- 消息模板（支持 {user_name} 等变量）
    priority    INT NOT NULL DEFAULT 0,        -- 优先级（高优先级先匹配）
    active_hours VARCHAR(32),                  -- 生效时段（如 "18:00-06:00"，NULL=全天）
    enabled     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### conditions 示例

```json
// VIP 上机送热毛巾
{"membership_tier": {"in": ["黄金会员", "钻石会员"]}}

// 老顾客零食折扣
{"visit_count": {"gte": 20}}

// 通宵套餐推荐（仅晚间生效）
{"preferred_time": {"eq": "overnight"}}

// 新会员首充优惠
{"visit_count": {"lte": 2}, "membership_tier": {"eq": "普通会员"}}

// 生日关怀（需 user_profiles 增加 birthday 字段）
{"is_birthday": true}
```

### 触发时机

| 时机 | 入口 | 说明 |
|------|------|------|
| 首次上机 greeting | dispatcher → greeting 路径 | 匹配 care_rules，拼接到问候语后面 |
| 主动消息推送 | session_manager → proactive_push | 上机 N 分钟后未对话，主动推送关怀 |
| 时段触发 | 定时任务 | 如通宵用户凌晨 2 点推送"要不要来份夜宵？" |

### 匹配逻辑（伪代码）

```python
async def match_care_rules(user_id: str, site_id: str) -> list[dict]:
    """从 memory_facts 读用户属性，匹配 care_rules"""
    facts = await get_user_facts(user_id)  # {key: value} 扁平化
    rules = await get_active_rules(site_id)
    matched = []
    for rule in rules:
        if _evaluate_conditions(rule["conditions"], facts):
            matched.append(rule)
    return sorted(matched, key=lambda r: -r["priority"])[:3]  # 最多 3 条
```

### 商家配置场景举例

| 规则名 | 条件 | 动作 | 内容模板 |
|--------|------|------|---------|
| VIP热毛巾 | 黄金/钻石会员 | greeting_addon | "VIP专属：本次上机赠送热毛巾，需要跟我说~" |
| 老顾客折扣 | visit_count ≥ 20 | greeting_addon | "老顾客福利：今天零食 8 折~" |
| 通宵套餐 | preferred_time=overnight | proactive_message | "通宵套餐已备好：饮料+泡面+毛巾 只要 25 元~" |
| 新会员首充 | visit_count ≤ 2 + 普通会员 | greeting_addon | "新会员首充满100送20，要了解一下吗？" |
| 生日关怀 | 生日当天 | greeting_addon | "生日快乐！今天上机时长买一送一~" |
| 夜宵提醒 | 上机超 4 小时 | service_reminder | "上了好几个小时了，要不要来份夜宵补充能量？" |

### 实施依赖

1. **商家后台**：提供 care_rules 的 CRUD 界面（陈雪松负责）
2. **记忆系统**：membership_tier / visit_count 等 facts 已就位（已完成）
3. **主动推送能力**：需要 session_manager 支持向活跃 session 推送消息（待开发）

---

## 风险和注意事项

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| Redis 挂了 | 画像读取走 DB 直查，延迟增加 ~5ms | memory_cache 有三级降级（Redis → DB → facts 拼装）|
| 正则模式覆盖不全 | 部分用户偏好未被采集 | 后续加 LLM 辅助提取补充，当前阶段可接受 |
| Session 超时扫描遗漏 | 服务重启后内存 dict 丢失 | 启动时从 langgraph_sessions 表恢复最近活跃的 session |
| _merge_json_array 性能 | 大数组 merge 慢 | 上限 20 项，实际不会有性能问题 |
| conversation_messages 清理误删 | 未提炼的 session 消息被删 | 清理任务只删 30 天前的数据，session 超时才 15 分钟 |
