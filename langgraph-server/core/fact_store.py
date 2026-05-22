"""[M3-T0 / MOII-305] fact_store — fact 表通用 UPSERT 基础设施。

memory_writer.py 里 `_upsert_fact` 185 行包含 4 段通用机制（advisory lock /
array merge / UPSERT SQL 模板 / log SQL 模板 / action 推断），M3 阶段
shop_facts 接入会面临同样的逻辑重复。本模块抽取这 5 个 helper，让 fact 表
新增时只写业务专属部分（validation / confidence 推断 / update_clause）。

设计原则（Karpathy 4）：
- 只抽真正通用的（pg lock key 计算 / JSON array merge / SQL 模板生成 / action 推断）
- 业务逻辑（validation / confidence 推断 / update_clause）留在 caller
- update_clause 由 caller 提供完整字符串：业务差异大不参数化（memory_facts 的
  source_count 累加规则 / sync_version 自增 / confidence CASE 表达式各不相同）

不抽的（留 caller）：
- value 类型 / size validation
- confidence 推断（source-based 推 1.0 / 0.5 等）
- expire 计算（业务相关）
- UPSERT update_clause（业务规则差异大）

参考: docs/architecture/m3-t0-fact-store-design.md
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FactStoreConfig:
    """fact 表 schema 描述 — lifespan 启动期注册一次，运行时只读。

    用法（memory_facts）:
        MEMORY_FACTS_CONFIG = FactStoreConfig(
            table_name="memory_facts",
            log_table="memory_fact_log",
            unique_key_columns=("paper_id", "category", "key"),
            value_columns=(
                "value", "value_type", "confidence", "source", "source_count",
                "scope", "origin_site_id", "sync_status", "expired_at",
            ),
            log_value_columns=("old_value", "new_value", "trigger", "conversation_id"),
        )

    用法（shop_facts，M3 阶段加）：
        SHOP_FACTS_CONFIG = FactStoreConfig(
            table_name="shop_facts",
            log_table="shop_fact_log",
            unique_key_columns=("shop_id", "category", "key"),
            value_columns=("value", "value_type", "confidence", "source",
                           "source_count", "expired_at"),
            log_value_columns=("old_value", "new_value", "trigger", "operator_id"),
        )

    [陈洪印 review #151 P2] columns 字段用 tuple 而非 list — frozen dataclass 只防
    重新赋值，但 list 仍可被外部 .append() 修改。tuple 是真正的 immutable。
    __post_init__ 兼容 list 传入自动转 tuple（向后兼容）。
    """
    table_name: str
    log_table: str
    unique_key_columns: tuple[str, ...]
    value_columns: tuple[str, ...]
    log_value_columns: tuple[str, ...]

    def __post_init__(self) -> None:
        # 兼容 list 传入（caller 可继续传 list，内部存 tuple）
        for field_name in ("unique_key_columns", "value_columns", "log_value_columns"):
            val = getattr(self, field_name)
            if not isinstance(val, tuple):
                # frozen dataclass 必须用 object.__setattr__ 改字段
                object.__setattr__(self, field_name, tuple(val))


def compute_advisory_lock_key(unique_key_values: dict[str, str]) -> str:
    """生成 pg_advisory_xact_lock(hashtext(...)) 的字符串输入。

    按 key 字典序拼接成 ':' 分隔字符串，保证同一 (paper_id, category, key)
    无论 dict 迭代顺序如何都得到稳定的 hash 输入，hashtext 才稳定串行化。

    Args:
        unique_key_values: { unique_key_column: value }，如
            {"paper_id": "p1", "category": "habit", "key": "smoking"}

    Returns:
        字典序拼接后的字符串，如 "habit:smoking:p1"（按 col 名 a-z 序）
    """
    return ":".join(str(unique_key_values[k]) for k in sorted(unique_key_values))


def merge_array_values(old_json: str, new_json: str, max_items: int = 20) -> str:
    """合并两个 JSON array 字符串，去重保序，cap max_items。

    用于 array 类型 fact 的"追加去重"语义（如 played_games 列表）。
    解析失败 → 返新值并 warn（caller 决定后续处理）。

    Args:
        old_json: 旧 array JSON 字符串（如 '["lol", "cs"]'）
        new_json: 新 array JSON 字符串
        max_items: 合并后保留前 N 个（去重后按出现顺序）

    Returns:
        merge 后的 JSON 字符串 ensure_ascii=False（保留中文原文）。
        任一侧解析失败返新值。
    """
    try:
        old_arr = json.loads(old_json)
        new_arr = json.loads(new_json)
    except (json.JSONDecodeError, TypeError):
        logger.warning(
            "fact_store.merge_array_values 解析失败，用新值覆盖: old=%r new=%r",
            old_json, new_json,
        )
        return new_json
    if not isinstance(old_arr, list) or not isinstance(new_arr, list):
        logger.warning(
            "fact_store.merge_array_values 非 list，用新值覆盖: old_type=%s new_type=%s",
            type(old_arr).__name__, type(new_arr).__name__,
        )
        return new_json
    # dict.fromkeys 去重保序（Python 3.7+ 字典插入序）
    # [陈洪印 review #151 P1] dict/list 等 unhashable 元素会让 fromkeys 抛 TypeError，
    # 原 memory_writer 内联逻辑遇此情况 fallback 新值，本函数保持同语义防回退。
    try:
        combined = list(dict.fromkeys(old_arr + new_arr))[:max_items]
    except TypeError:
        logger.warning(
            "fact_store.merge_array_values 元素 unhashable (dict/list)，用新值覆盖: old=%r new=%r",
            old_json, new_json,
        )
        return new_json
    return json.dumps(combined, ensure_ascii=False)


def build_upsert_sql(config: FactStoreConfig, update_clause: str) -> str:
    """生成 INSERT ... ON CONFLICT DO UPDATE SQL 模板。

    update_clause 由 caller 提供完整字符串（业务规则差异大不参数化）。

    占位符顺序: unique_key_columns + value_columns，从 $1 起。

    Args:
        config: FactStoreConfig
        update_clause: ON CONFLICT DO UPDATE SET 后的字符串，引用 $N
            或 EXCLUDED.col / table.col。caller 负责写完整正确的 SQL。

    Returns:
        SQL 字符串（含前后空白，可直接 conn.execute）

    Example:
        sql = build_upsert_sql(MEMORY_FACTS_CONFIG, '''
            value = $4, ...
        ''')
        await conn.execute(sql, paper_id, category, key, value, ...)
    """
    all_cols = config.unique_key_columns + config.value_columns
    placeholders = [f"${i+1}" for i in range(len(all_cols))]
    cols_str = ", ".join(all_cols)
    placeholders_str = ", ".join(placeholders)
    conflict_str = ", ".join(config.unique_key_columns)
    return (
        f"INSERT INTO {config.table_name} ({cols_str})\n"
        f"VALUES ({placeholders_str})\n"
        f"ON CONFLICT ({conflict_str}) DO UPDATE SET\n"
        f"{update_clause}"
    )


def build_log_sql(config: FactStoreConfig) -> str:
    """生成 log table INSERT SQL 模板。

    log 表 schema: unique_keys + "action" + log_value_columns
    占位符顺序与 column 顺序对应，从 $1 起。

    Args:
        config: FactStoreConfig

    Returns:
        INSERT SQL 字符串

    Example:
        sql = build_log_sql(MEMORY_FACTS_CONFIG)
        await conn.execute(sql, paper_id, category, key, action,
                           old_value, value, trigger, conversation_id)
    """
    cols = config.unique_key_columns + ("action",) + config.log_value_columns
    placeholders = [f"${i+1}" for i in range(len(cols))]
    return (
        f"INSERT INTO {config.log_table} ({', '.join(cols)})\n"
        f"VALUES ({', '.join(placeholders)})"
    )


def infer_action(had_old_row: bool, value_type: str) -> str:
    """根据是否已有 row + value_type 推 action（用于 log）。

    - had_old_row=False → "create"（首次插入）
    - had_old_row=True + array → "merge"（array merge 路径）
    - had_old_row=True + string/其他 → "update"（覆盖式更新）
    """
    if not had_old_row:
        return "create"
    return "merge" if value_type == "array" else "update"
