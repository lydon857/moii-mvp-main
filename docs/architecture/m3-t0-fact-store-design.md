# M3-T0 fact_store 抽取设计

**Task**: MOII-305 (task_number=485)
**Deadline**: 2026-05-30
**Estimated**: 3h (AI 辅助 3x)
**Owner**: 邓晖
**Status**: 已实施（PR #151）

> 状态变更（2026-05-21）：原 2026-05-20 写"调研 / 设计阶段（PR 堆积中暂未实施）"，PR stack (#141-#146) 全部 merged 后启动实施，已 push 到 PR #151（含 `core/fact_store.py` + 5 helper + memory_writer 接入 + 28 case 单测）。后续 M3-T1 shop_facts schema 用本文档 §7 配置。

## 1. 现状 _upsert_fact 解构（memory_writer.py:270-453）

185 行函数，分 7 段：

| # | 段 | 行 | 性质 | 抽离判断 |
|---|---|---|---|---|
| 1 | 入口 validation | 300-348 | 业务（value 类型 / array JSON / 大小 cap）| ❌ 不抽（memory_facts 专属语义）|
| 2 | confidence 防御 warn | 350-370 | 业务（v0a-warn-only）| ❌ 不抽 |
| 3 | advisory_xact_lock | 382-386 | **通用** array 并发保护 | ✅ 抽 |
| 4 | 读旧值 + array merge | 390-415 | **通用** read-modify-write 模式 | ✅ 抽（merge 算法可参数化）|
| 5 | desired_confidence 推断 | 421 | 业务（explicit/inferred → 1.0/0.5）| ❌ 不抽 |
| 6 | UPSERT SQL | 423-445 | **通用** INSERT ON CONFLICT 模式 | ✅ 抽（参数化 table/columns/conflict_cols）|
| 7 | log 落库 | 447-452 | **通用** action 推断 + log INSERT | ✅ 抽 |

## 2. 抽离边界 — fact_store 提供什么

**不抽的（留 memory_writer 业务层）**：
- value 类型 / array JSON / 大小 cap validation — memory_facts 专属
- confidence 推断（explicit/inferred → 1.0/0.5） — memory_facts 业务规则
- expire 计算（依赖 MemoryKey enum） — memory_facts 专属
- caller validation 错误信息（提示用户用 json.dumps 等）

**抽的（fact_store 通用机制）**：
- `compute_advisory_lock_key(unique_keys) → str` — 算锁 key 字符串
- `merge_array_values(old, new, max_items) → str` — Python 侧合并去重 cap
- `build_upsert_sql(table, all_cols, conflict_cols, update_expr) → str` — UPSERT SQL 模板生成
- `build_log_sql(log_table, log_cols) → str` — log INSERT SQL 模板生成
- `infer_action(old_row, value_type) → str` — "create" | "update" | "merge"

## 3. fact_store API 草案

```python
# core/fact_store.py

from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class FactStoreConfig:
    """每个 fact 表的 schema 描述（lifespan 注册）"""
    table_name: str               # "memory_facts" / "shop_facts"
    log_table: str                # "memory_fact_log" / "shop_fact_log"
    unique_key_columns: list[str] # ["paper_id", "category", "key"]
    value_columns: list[str]      # ["value", "value_type", "confidence", "source", ...]
    log_value_columns: list[str]  # ["old_value", "new_value", "trigger", "conversation_id"]


def compute_advisory_lock_key(unique_key_values: dict[str, Any]) -> str:
    """生成 advisory_xact_lock 的 hashtext 输入 — 按 key 字典序连接 ':'"""
    return ":".join(str(unique_key_values[k]) for k in sorted(unique_key_values))


def merge_array_values(old_json: str, new_json: str, max_items: int = 20) -> str:
    """合并两个 JSON array 字符串，去重保序，cap max_items。

    解析失败 → 返新值（caller 决定是否 raise）。
    """
    import json
    try:
        old_arr = json.loads(old_json)
        new_arr = json.loads(new_json)
    except (json.JSONDecodeError, TypeError):
        return new_json
    combined = list(dict.fromkeys(old_arr + new_arr))[:max_items]
    return json.dumps(combined, ensure_ascii=False)


def build_upsert_sql(
    config: FactStoreConfig,
    update_clause: str,  # caller 提供 ON CONFLICT DO UPDATE SET ... 字符串
) -> str:
    """生成 INSERT ... ON CONFLICT DO UPDATE SQL 模板。

    NOTE: update_clause 由 caller 提供完整字符串（业务逻辑差异大不参数化）。
    """
    all_cols = config.unique_key_columns + config.value_columns
    placeholders = [f"${i+1}" for i in range(len(all_cols))]
    cols_str = ", ".join(all_cols)
    placeholders_str = ", ".join(placeholders)
    conflict_str = ", ".join(config.unique_key_columns)
    return f"""
        INSERT INTO {config.table_name} ({cols_str})
        VALUES ({placeholders_str})
        ON CONFLICT ({conflict_str}) DO UPDATE SET
            {update_clause}
    """


def build_log_sql(config: FactStoreConfig) -> str:
    """生成 log table INSERT SQL"""
    cols = config.unique_key_columns + ["action"] + config.log_value_columns
    placeholders = [f"${i+1}" for i in range(len(cols))]
    return f"""
        INSERT INTO {config.log_table} ({", ".join(cols)})
        VALUES ({", ".join(placeholders)})
    """


def infer_action(had_old_row: bool, value_type: str) -> str:
    """根据是否有 old_row + value_type 推 action"""
    if not had_old_row:
        return "create"
    return "merge" if value_type == "array" else "update"
```

## 4. memory_writer.py 改造

`_upsert_fact` 改为薄包装，使用 fact_store helper：

```python
from core import fact_store

MEMORY_FACTS_CONFIG = fact_store.FactStoreConfig(
    table_name="memory_facts",
    log_table="memory_fact_log",
    unique_key_columns=["paper_id", "category", "key"],
    value_columns=[
        "value", "value_type", "confidence", "source", "source_count",
        "scope", "origin_site_id", "sync_status", "expired_at",
    ],
    log_value_columns=["old_value", "new_value", "trigger", "conversation_id"],
)

async def _upsert_fact(conn, paper_id, fact, conversation_id, site_id=""):
    # ── validation (memory_facts 专属) ── 保持不变
    # ... value 类型 / array JSON / 大小 cap 检查 ...

    category, key = fact["category"], fact["key"]
    source = fact.get("source", "inferred")
    scope = fact.get("scope", "syncable")
    expired_at = _compute_expired_at(key)

    # ── 并发锁（fact_store helper）──
    if value_type == "array":
        lock_key = fact_store.compute_advisory_lock_key({
            "paper_id": paper_id, "category": category, "key": key,
        })
        await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", lock_key)

    # ── 读旧 + array merge（fact_store helper）──
    old_row = await conn.fetchrow(
        "SELECT value, value_type FROM memory_facts WHERE paper_id=$1 AND category=$2 AND key=$3",
        paper_id, category, key,
    )
    old_value = old_row["value"] if old_row else None
    if value_type == "array" and old_row and old_row["value_type"] == "array":
        value = fact_store.merge_array_values(old_row["value"], value, max_items=20)
        if len(value) > _MAX_VALUE_CHARS:
            raise ValueError(f"merged array too large ({len(value)})")

    desired_confidence = 1.0 if source in ("explicit_user", "explicit") else 0.5

    # ── UPSERT（fact_store SQL 模板 + memory_facts 自己的 update_clause）──
    update_clause = """
        value = $4, value_type = $5,
        confidence = CASE WHEN EXCLUDED.confidence = 1.0 THEN 1.0
                          ELSE LEAST(memory_facts.confidence + 0.1, 0.9) END,
        source = $7,
        source_count = memory_facts.source_count + 1,
        scope = $8, sync_status = 'pending',
        sync_version = memory_facts.sync_version + 1,
        expired_at = $10, updated_at = NOW()
    """
    sql = fact_store.build_upsert_sql(MEMORY_FACTS_CONFIG, update_clause)
    await conn.execute(sql, paper_id, category, key, value, value_type,
                       desired_confidence, source, 1, scope,
                       site_id or None, "pending", expired_at)
    # ↑ 注：参数顺序按 unique_keys + value_columns，未来有 schema 修改要同步

    # ── log（fact_store SQL 模板）──
    action = fact_store.infer_action(bool(old_row), value_type)
    log_sql = fact_store.build_log_sql(MEMORY_FACTS_CONFIG)
    await conn.execute(log_sql, paper_id, category, key, action,
                       old_value, value, "session_end", conversation_id)
```

## 5. 风险 + 行为一致性验证

### 风险

| 风险 | 缓解 |
|---|---|
| SQL 模板 generate vs 手工写 SQL 字符串差异 → 字节级 diff fail | `test_fact_store_sql_template.py` 比对 generated SQL 跟原 SQL 字符串 |
| 参数顺序变化 → 调用方 conn.execute 传错 | 测试用真实参数跑 + diff 数据库行 |
| advisory_lock_key 生成顺序不稳定 | sorted(unique_keys) 字典序 |
| array merge 解析失败行为变 | 测试覆盖 invalid JSON / 类型错 |
| update_clause 由 caller 提供 → SQL injection 风险 | caller 是内部代码，不接 user input |

### 验证步骤（PR 实施时）

1. **SQL 模板等价**：`test_fact_store.py` 比对 `build_upsert_sql(MEMORY_FACTS_CONFIG, update_clause)` 输出 vs 原 SQL（normalize whitespace 后字符串相等）
2. **行为回归**：`test_memory_writer.py` 现有所有 case 必须 100% 绿
3. **集成测试**：跑 demo seed `scripts/demo-reset.sh` 后验证 memory_facts 表数据跟 main 一样
4. **新单测**：`test_fact_store.py` ≥90% 覆盖
5. **e2e docker**：chat-messages 触发 S4 反向训练写 memory_fact → 看 memory_facts 行有没有 source / source_count / confidence 累加正确

## 6. 后续 PR 拆分（可选）

如果一个 PR 太大，可拆：

- **M3-T0a (~400 行)**：core/fact_store.py 基础设施 + test_fact_store.py 单测
- **M3-T0b (~400 行)**：memory_writer.py 接入 fact_store + 回归测试
- **M3-T0c (~150 行)**：清理 + 文档

但 description 说"行数 1000-1300" + AI 辅助 3h，应该可以一个 PR 完成。

## 7. shop_facts 未来使用示例（验证抽象通用性）

```python
SHOP_FACTS_CONFIG = fact_store.FactStoreConfig(
    table_name="shop_facts",
    log_table="shop_fact_log",
    unique_key_columns=["shop_id", "category", "key"],
    value_columns=["value", "value_type", "confidence", "source", "source_count", "expired_at"],
    log_value_columns=["old_value", "new_value", "trigger", "operator_id"],
)
```

shop_facts 没有 `scope` / `origin_site_id` / `sync_status` / `sync_version`（不需要跨店同步）— 通过 `value_columns` list 灵活配置。

## 8. 实施时机

按 5/20 owner 决策"暂停堆 PR"：

- **触发条件**：PR #141 / #142 中 2-3 个 merged → review 通道 free → 启动 M3-T0
- **最晚 5/27** 开始实施（留 2-3 天 buffer 到 5/30 deadline）
- **预计实施时间**：3h AI 辅助 + 1h review fix = 4h
