"""[M3-T0 / MOII-305] core/fact_store.py 单测。

覆盖：
- FactStoreConfig: dataclass frozen + 字段契约
- compute_advisory_lock_key: 字典序稳定 / 单 key / 多 key
- merge_array_values: 去重保序 / cap / 解析失败 fallback / 非 list 类型
- build_upsert_sql: placeholder 顺序 / column 拼接 / update_clause 嵌入
- build_log_sql: log table column 顺序 (unique + action + log_value)
- infer_action: create / update / merge 三态

运行：
    cd langgraph-server
    python -m pytest tests/test_fact_store.py -v
"""

from __future__ import annotations

import json

import pytest

from core import fact_store
from core.fact_store import FactStoreConfig


# 通用 fixtures
@pytest.fixture
def memory_facts_config() -> FactStoreConfig:
    return FactStoreConfig(
        table_name="memory_facts",
        log_table="memory_fact_log",
        unique_key_columns=["paper_id", "category", "key"],
        value_columns=[
            "value", "value_type", "confidence", "source", "source_count",
            "scope", "origin_site_id", "sync_status", "expired_at",
        ],
        log_value_columns=["old_value", "new_value", "trigger", "conversation_id"],
    )


@pytest.fixture
def shop_facts_config() -> FactStoreConfig:
    """M3 阶段 shop_facts 表的预期 config（验证抽象通用性）"""
    return FactStoreConfig(
        table_name="shop_facts",
        log_table="shop_fact_log",
        unique_key_columns=["shop_id", "category", "key"],
        value_columns=["value", "value_type", "confidence", "source",
                       "source_count", "expired_at"],
        log_value_columns=["old_value", "new_value", "trigger", "operator_id"],
    )


# ── FactStoreConfig ─────────────────────────────────


class TestFactStoreConfig:
    def test_config_has_5_required_fields(self, memory_facts_config):
        assert memory_facts_config.table_name == "memory_facts"
        assert memory_facts_config.log_table == "memory_fact_log"
        assert memory_facts_config.unique_key_columns == ("paper_id", "category", "key")
        assert memory_facts_config.value_columns[0] == "value"
        assert memory_facts_config.log_value_columns[0] == "old_value"

    def test_config_is_frozen(self, memory_facts_config):
        """FactStoreConfig 是 frozen dataclass，不可改字段"""
        import dataclasses
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            memory_facts_config.table_name = "evil"  # type: ignore[misc]

    def test_two_configs_are_independent(self, memory_facts_config, shop_facts_config):
        """memory_facts 和 shop_facts config 互不干扰"""
        assert memory_facts_config.table_name != shop_facts_config.table_name
        assert "paper_id" in memory_facts_config.unique_key_columns
        assert "shop_id" in shop_facts_config.unique_key_columns
        assert "paper_id" not in shop_facts_config.unique_key_columns

    def test_columns_stored_as_tuple_immutable(self, memory_facts_config):
        """[陈洪印 review #151 P2] columns 字段必须存 tuple（真 immutable），
        防 frozen dataclass 字段被外部 .append() / .pop() 修改。"""
        assert isinstance(memory_facts_config.unique_key_columns, tuple)
        assert isinstance(memory_facts_config.value_columns, tuple)
        assert isinstance(memory_facts_config.log_value_columns, tuple)
        # tuple 无 append 方法（运行时确认）
        with pytest.raises(AttributeError):
            memory_facts_config.unique_key_columns.append("evil")  # type: ignore[attr-defined]

    def test_config_accepts_list_input_converts_to_tuple(self):
        """向后兼容：caller 传 list 自动转 tuple"""
        cfg = FactStoreConfig(
            table_name="t",
            log_table="t_log",
            unique_key_columns=["a", "b"],  # type: ignore[arg-type]
            value_columns=["x"],  # type: ignore[arg-type]
            log_value_columns=["y"],  # type: ignore[arg-type]
        )
        assert isinstance(cfg.unique_key_columns, tuple)
        assert cfg.unique_key_columns == ("a", "b")


# ── compute_advisory_lock_key ─────────────────────────


class TestComputeAdvisoryLockKey:
    def test_single_key(self):
        assert fact_store.compute_advisory_lock_key({"paper_id": "p1"}) == "p1"

    def test_multi_key_sorted_lexicographically(self):
        """按 key 字典序拼接，与 dict 迭代顺序无关"""
        d1 = {"paper_id": "p1", "category": "habit", "key": "smoking"}
        d2 = {"key": "smoking", "category": "habit", "paper_id": "p1"}  # 不同迭代序
        # 字典序: category < key < paper_id
        assert fact_store.compute_advisory_lock_key(d1) == "habit:smoking:p1"
        assert fact_store.compute_advisory_lock_key(d2) == "habit:smoking:p1"
        assert fact_store.compute_advisory_lock_key(d1) == fact_store.compute_advisory_lock_key(d2)

    def test_non_string_values_coerced_to_str(self):
        """非 string value 自动 str() — 比如 int shop_id"""
        result = fact_store.compute_advisory_lock_key({"shop_id": 100, "key": "k"})
        assert result == "k:100"

    def test_empty_dict_returns_empty_string(self):
        assert fact_store.compute_advisory_lock_key({}) == ""


# ── merge_array_values ────────────────────────────────


class TestMergeArrayValues:
    def test_merge_dedup_preserve_order(self):
        """合并去重保序（Python dict.fromkeys 行为）"""
        result = fact_store.merge_array_values('["a", "b"]', '["b", "c"]')
        assert json.loads(result) == ["a", "b", "c"]

    def test_merge_cap_max_items(self):
        """超 max_items 截断"""
        old = json.dumps(list(range(15)))
        new = json.dumps(list(range(15, 30)))
        result = fact_store.merge_array_values(old, new, max_items=20)
        assert len(json.loads(result)) == 20
        assert json.loads(result) == list(range(20))

    def test_merge_old_invalid_json_returns_new(self):
        """old 解析失败 → 返新值"""
        result = fact_store.merge_array_values("not-json", '["a", "b"]')
        assert result == '["a", "b"]'

    def test_merge_new_invalid_json_returns_new(self):
        """new 解析失败 → 也返新值（caller 应在 validation 阶段过滤）"""
        result = fact_store.merge_array_values('["a"]', "not-json")
        assert result == "not-json"

    def test_merge_non_list_returns_new(self):
        """JSON 合法但不是 list（如 dict / scalar）→ 返新值"""
        result = fact_store.merge_array_values('{"k": "v"}', '["a"]')
        assert result == '["a"]'

    def test_merge_preserves_chinese_no_unicode_escape(self):
        """ensure_ascii=False 保留中文原文，便于 DB 存储 / log 可读"""
        result = fact_store.merge_array_values('["中文"]', '["English"]')
        assert "中文" in result
        assert "\\u" not in result  # 不被 escape

    def test_merge_unhashable_dict_items_fallback_to_new(self):
        """[陈洪印 review #151 P1] array 元素为 dict（unhashable）→ dict.fromkeys
        会抛 TypeError，应 fallback 返新值（跟 memory_writer 内联老逻辑同语义，防回退）"""
        old = '[{"k": 1}, {"k": 2}]'
        new = '[{"k": 3}]'
        result = fact_store.merge_array_values(old, new)
        assert result == new  # fallback 用新值，不崩

    def test_merge_unhashable_list_items_fallback_to_new(self):
        """array 元素为 list（也是 unhashable）→ 同样 fallback"""
        result = fact_store.merge_array_values('[[1, 2], [3, 4]]', '[[5, 6]]')
        assert result == '[[5, 6]]'


# ── build_upsert_sql ─────────────────────────────────


class TestBuildUpsertSql:
    def test_placeholder_count_matches_total_columns(self, memory_facts_config):
        """占位符数量 = unique_keys + value_columns 总数"""
        sql = fact_store.build_upsert_sql(memory_facts_config, "value = EXCLUDED.value")
        # memory_facts: 3 unique + 9 value = 12 columns → $1-$12
        assert "$12" in sql
        assert "$13" not in sql

    def test_includes_table_name(self, memory_facts_config):
        sql = fact_store.build_upsert_sql(memory_facts_config, "value = EXCLUDED.value")
        assert "INSERT INTO memory_facts" in sql

    def test_conflict_uses_unique_keys(self, memory_facts_config):
        """ON CONFLICT (...) 用 unique_key_columns，逗号空格分隔"""
        sql = fact_store.build_upsert_sql(memory_facts_config, "value = EXCLUDED.value")
        assert "ON CONFLICT (paper_id, category, key)" in sql

    def test_update_clause_embedded(self, memory_facts_config):
        """caller 提供的 update_clause 原样嵌入"""
        clause = "value = EXCLUDED.value, source_count = memory_facts.source_count + 1"
        sql = fact_store.build_upsert_sql(memory_facts_config, clause)
        assert clause in sql

    def test_shop_facts_config_different_columns(self, shop_facts_config):
        """shop_facts 用不同 columns → SQL 自动适配"""
        sql = fact_store.build_upsert_sql(shop_facts_config, "value = EXCLUDED.value")
        # shop_facts: 3 unique + 6 value = 9 columns → $1-$9
        assert "INSERT INTO shop_facts" in sql
        assert "ON CONFLICT (shop_id, category, key)" in sql
        assert "$9" in sql
        assert "$10" not in sql

    def test_column_order_in_sql_matches_config_order(self, memory_facts_config):
        """INSERT 列顺序必须与 config 一致（caller 按此顺序传参）"""
        sql = fact_store.build_upsert_sql(memory_facts_config, "value = EXCLUDED.value")
        expected_cols = "paper_id, category, key, value, value_type, confidence, source, source_count, scope, origin_site_id, sync_status, expired_at"
        assert expected_cols in sql


# ── build_log_sql ────────────────────────────────────


class TestBuildLogSql:
    def test_includes_log_table(self, memory_facts_config):
        sql = fact_store.build_log_sql(memory_facts_config)
        assert "INSERT INTO memory_fact_log" in sql

    def test_column_order_unique_then_action_then_log_value(self, memory_facts_config):
        """log column 顺序 = unique_keys + 'action' + log_value_columns"""
        sql = fact_store.build_log_sql(memory_facts_config)
        expected = "paper_id, category, key, action, old_value, new_value, trigger, conversation_id"
        assert expected in sql

    def test_placeholder_count_matches(self, memory_facts_config):
        """log_sql 占位符 = 3 unique + 1 action + 4 log_value = 8 个"""
        sql = fact_store.build_log_sql(memory_facts_config)
        assert "$8" in sql
        assert "$9" not in sql

    def test_shop_facts_log_uses_operator_id(self, shop_facts_config):
        """shop_facts log 用 operator_id 而非 conversation_id"""
        sql = fact_store.build_log_sql(shop_facts_config)
        assert "operator_id" in sql
        assert "conversation_id" not in sql


# ── infer_action ─────────────────────────────────────


class TestInferAction:
    def test_no_old_row_returns_create(self):
        assert fact_store.infer_action(False, "string") == "create"
        assert fact_store.infer_action(False, "array") == "create"

    def test_old_row_string_returns_update(self):
        assert fact_store.infer_action(True, "string") == "update"

    def test_old_row_array_returns_merge(self):
        assert fact_store.infer_action(True, "array") == "merge"

    def test_old_row_unknown_type_returns_update(self):
        """未来若加新 value_type（json / number），默认 update 语义"""
        assert fact_store.infer_action(True, "json") == "update"
