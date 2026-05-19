"""#426 反向训练 Commit 1 单测 — TASTE_PREF 新 enum + explicit_user source 优先级。

测试覆盖：
- MemoryKey.TASTE_PREF 在 enum / KEY_META / VALID_KEYS / ARRAY_KEYS 里
- _dedup_facts 三档优先级：explicit_user > explicit > inferred
- _upsert_fact 中 explicit_user source 走 confidence=1.0 路径
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest

from memory.memory_keys import ARRAY_KEYS, KEY_META, VALID_KEYS, MemoryKey
from memory.memory_writer import _dedup_facts, _upsert_fact


# ── TASTE_PREF enum 注册 ───────────────────────────────

def test_taste_pref_in_enum():
    assert MemoryKey.TASTE_PREF.value == "taste_pref"
    assert "taste_pref" in VALID_KEYS


def test_taste_pref_meta_food_category_array():
    meta = KEY_META[MemoryKey.TASTE_PREF]
    assert meta["category"] == "food"
    assert meta["value_type"] == "array"
    assert meta["scope"] == "syncable"
    assert meta.get("expire_days") is None  # 偏好不过期


def test_taste_pref_in_array_keys():
    assert "taste_pref" in ARRAY_KEYS


# ── source 三档优先级 dedup ─────────────────────────────

def test_dedup_explicit_user_beats_explicit():
    """explicit_user (用户主动说) 优先级 > explicit (工具结果)"""
    facts = [
        {"category": "food", "key": "taste_pref",
         "value": json.dumps(["甜"]), "value_type": "array",
         "source": "explicit", "scope": "syncable"},
        {"category": "food", "key": "taste_pref",
         "value": json.dumps(["辣"]), "value_type": "array",
         "source": "explicit_user", "scope": "syncable"},
    ]
    merged = _dedup_facts(facts)
    assert len(merged) == 1
    assert merged[0]["source"] == "explicit_user"
    assert json.loads(merged[0]["value"]) == ["辣"]


def test_dedup_explicit_user_beats_inferred():
    """explicit_user 优先级 > inferred"""
    facts = [
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["可乐"]), "value_type": "array",
         "source": "inferred", "scope": "syncable"},
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["红牛"]), "value_type": "array",
         "source": "explicit_user", "scope": "syncable"},
    ]
    merged = _dedup_facts(facts)
    assert len(merged) == 1
    assert merged[0]["source"] == "explicit_user"


def test_dedup_explicit_still_beats_inferred():
    """旧行为不破：explicit > inferred 仍然成立"""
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


def test_dedup_same_priority_array_merges():
    """同 source 等级（如两条都是 explicit_user）→ array 值合并"""
    facts = [
        {"category": "food", "key": "taste_pref",
         "value": json.dumps(["辣"]), "value_type": "array",
         "source": "explicit_user", "scope": "syncable"},
        {"category": "food", "key": "taste_pref",
         "value": json.dumps(["甜"]), "value_type": "array",
         "source": "explicit_user", "scope": "syncable"},
    ]
    merged = _dedup_facts(facts)
    assert len(merged) == 1
    assert set(json.loads(merged[0]["value"])) == {"辣", "甜"}


# ── upsert: explicit_user 走 confidence=1.0 ────────────

@pytest.mark.asyncio
async def test_upsert_explicit_user_sets_confidence_one():
    conn = AsyncMock()
    conn.fetchrow.return_value = None  # 新行
    conn.execute = AsyncMock()

    fact = {
        "category": "food",
        "key": "taste_pref",
        "value": json.dumps(["辣"]),
        "value_type": "array",
        "source": "explicit_user",
        "scope": "syncable",
    }
    await _upsert_fact(conn, "paper-1", fact, conversation_id="conv-1")

    # array 路径会做 3 次 execute：(1) pg_advisory_xact_lock (2) INSERT memory_facts (3) INSERT memory_fact_log
    # 用 SQL prefix 搜 INSERT memory_facts 那次，对未来再加 execute 调用稳健
    assert conn.execute.call_count == 3
    insert_call = next(
        c for c in conn.execute.call_args_list
        if c.args and "INSERT INTO memory_facts" in c.args[0]
    )
    args = insert_call.args
    # INSERT memory_facts 参数：(query, paper_id, category, key, value, value_type, confidence, source, scope, site_id, expired_at)
    confidence_passed = args[6]
    source_passed = args[7]
    assert confidence_passed == 1.0
    assert source_passed == "explicit_user"
