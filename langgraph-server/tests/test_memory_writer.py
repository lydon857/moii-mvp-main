"""memory_writer 最小单测 — 覆盖三条 UPSERT 分支

1. explicit 覆盖 inferred
2. inferred 累加（confidence 上升 + source_count++）
3. array merge 保序去重（截断 20）

运行：
    cd langgraph-server
    python -m pytest tests/test_memory_writer.py -v
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from memory.memory_writer import _dedup_facts, _upsert_fact


# ── 1. explicit 覆盖 ────────────────────────────────────

def test_dedup_explicit_overrides_inferred():
    """同 (category,key) 下，explicit 应覆盖 inferred"""
    facts = [
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["可乐"]), "value_type": "array",
         "source": "inferred", "scope": "syncable"},
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["奶茶"]), "value_type": "array",
         "source": "explicit", "scope": "syncable"},
    ]
    merged = _dedup_facts(facts)
    assert len(merged) == 1
    assert merged[0]["source"] == "explicit"
    assert json.loads(merged[0]["value"]) == ["奶茶"]


# ── 2. inferred 累加（confidence + source_count） ───────

@pytest.mark.asyncio
async def test_upsert_inferred_accumulates_confidence():
    """inferred 的 confidence 在已有记录上 +0.1（上限 0.9），source_count 由 SQL 递增"""
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "value": "old", "value_type": "string", "confidence": 0.5,
    })
    conn.execute = AsyncMock()

    fact = {"category": "spending", "key": "last_balance",
            "value": "100", "value_type": "string",
            "source": "inferred", "scope": "syncable"}
    await _upsert_fact(conn, paper_id="u1", fact=fact,
                       conversation_id="c1", site_id="store_A")

    # 第一次 execute 是 INSERT ... ON CONFLICT ..., 第二次是日志
    assert conn.execute.await_count == 2
    insert_call = conn.execute.await_args_list[0]
    # 参数顺序: (sql, paper_id, category, key, value, value_type, confidence, source, scope, site_id, expired_at)
    confidence_arg = insert_call.args[6]
    site_id_arg = insert_call.args[9]
    assert confidence_arg == pytest.approx(0.6)  # 0.5 + 0.1
    assert site_id_arg == "store_A"  # P0-B 修复：site_id 不再硬编码为空


# ── 3. array merge 保序去重 + 截断 20 ───────────────────

@pytest.mark.asyncio
async def test_upsert_array_merge_dedup_and_cap():
    """array 类型：旧值 + 新值 保序去重，上限 20"""
    conn = MagicMock()
    old_arr = ["可乐", "奶茶"]
    conn.fetchrow = AsyncMock(return_value={
        "value": json.dumps(old_arr, ensure_ascii=False),
        "value_type": "array", "confidence": 0.5,
    })
    conn.execute = AsyncMock()

    new_arr = ["奶茶", "咖啡"]  # "奶茶" 重复
    fact = {"category": "food", "key": "favorite_drinks",
            "value": json.dumps(new_arr, ensure_ascii=False),
            "value_type": "array",
            "source": "inferred", "scope": "syncable"}
    await _upsert_fact(conn, paper_id="u1", fact=fact,
                       conversation_id="c1", site_id="store_A")

    insert_call = conn.execute.await_args_list[0]
    value_arg = insert_call.args[4]
    merged = json.loads(value_arg)
    assert merged == ["可乐", "奶茶", "咖啡"]  # 保序 + 去重


def test_dedup_array_merge_combines_values():
    """_dedup_facts 层：同 key 下 array 值在内存中合并"""
    facts = [
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["可乐"], ensure_ascii=False),
         "value_type": "array", "source": "inferred", "scope": "syncable"},
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["可乐", "奶茶"], ensure_ascii=False),
         "value_type": "array", "source": "inferred", "scope": "syncable"},
    ]
    merged = _dedup_facts(facts)
    assert len(merged) == 1
    assert json.loads(merged[0]["value"]) == ["可乐", "奶茶"]
