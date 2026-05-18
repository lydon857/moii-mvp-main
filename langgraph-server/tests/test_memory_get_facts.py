"""[D1] memory.get_facts 工具单测

跟 memory.get 互补：返 flat dict {category: {key: value}}，dispatcher / food / dispatcher_greeting
直读不用 walk list-of-dicts。

运行：
    cd langgraph-server
    python -m pytest tests/test_memory_get_facts.py -v
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.moii.tools.memory_tool import memory_get_facts


def _mock_pool(fetch_rows):
    """构造一个模拟的 asyncpg pool — pool.acquire() 是 async context manager 返 conn。"""
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=fetch_rows)

    @asynccontextmanager
    async def _acquire():
        yield conn

    pool = MagicMock()
    pool.acquire = _acquire
    return pool, conn


@pytest.mark.asyncio
async def test_empty_paper_id_returns_error():
    """paper_id 缺失 → 直接 error，不查 DB"""
    result = await memory_get_facts({}, client=None)
    assert "error" in result


@pytest.mark.asyncio
async def test_no_filter_returns_all_categories_flat():
    """无 filter → 返所有 category 的 {key: value}（flat dict）"""
    rows = [
        {"category": "demographics", "key": "sex", "value": "male", "value_type": "string", "confidence": 1.0},
        {"category": "demographics", "key": "age_range", "value": "25-34", "value_type": "string", "confidence": 1.0},
        {"category": "food", "key": "favorite_drinks", "value": json.dumps(["可乐", "奶茶"]),
         "value_type": "array", "confidence": 0.8},
    ]
    pool, _ = _mock_pool(rows)
    with patch("apps.moii.tools.memory_tool.get_pool", AsyncMock(return_value=pool)):
        result = await memory_get_facts({"paper_id": "u1"}, client=None)

    assert result["paper_id"] == "u1"
    assert result["facts_count"] == 3
    assert result["facts"]["demographics"] == {"sex": "male", "age_range": "25-34"}
    assert result["facts"]["food"]["favorite_drinks"] == ["可乐", "奶茶"]  # array 自动 JSON decode


@pytest.mark.asyncio
async def test_category_filter():
    """category=demographics → SQL 走 category 过滤分支"""
    rows = [
        {"category": "demographics", "key": "sex", "value": "female", "value_type": "string", "confidence": 1.0},
    ]
    pool, conn = _mock_pool(rows)
    with patch("apps.moii.tools.memory_tool.get_pool", AsyncMock(return_value=pool)):
        result = await memory_get_facts(
            {"paper_id": "u2", "category": "demographics"}, client=None,
        )

    assert result["facts"] == {"demographics": {"sex": "female"}}
    # 验证 SQL 用了 category 过滤路径（args 第 2 个参数是 category）
    sql_call = conn.fetch.await_args
    assert sql_call.args[2] == "demographics"


@pytest.mark.asyncio
async def test_keys_filter_cross_category():
    """keys=[sex, favorite_drinks] → 用 ANY($2) 接 list；跨 category 都返"""
    rows = [
        {"category": "demographics", "key": "sex", "value": "male", "value_type": "string", "confidence": 1.0},
        {"category": "food", "key": "favorite_drinks", "value": json.dumps(["啤酒"]),
         "value_type": "array", "confidence": 0.7},
    ]
    pool, conn = _mock_pool(rows)
    with patch("apps.moii.tools.memory_tool.get_pool", AsyncMock(return_value=pool)):
        result = await memory_get_facts(
            {"paper_id": "u3", "keys": ["sex", "favorite_drinks"]}, client=None,
        )

    assert result["facts"]["demographics"]["sex"] == "male"
    assert result["facts"]["food"]["favorite_drinks"] == ["啤酒"]
    # 验证 SQL 用 ANY($2) 路径
    sql_call = conn.fetch.await_args
    assert sql_call.args[2] == ["sex", "favorite_drinks"]


@pytest.mark.asyncio
async def test_same_key_multiple_rows_takes_first():
    """同 (category, key) 多条 → ORDER BY updated_at DESC 后取首条（最新）"""
    rows = [
        # SQL 已按 updated_at DESC 排，"new" 先返
        {"category": "food", "key": "favorite_drinks", "value": json.dumps(["new"]),
         "value_type": "array", "confidence": 0.9},
        {"category": "food", "key": "favorite_drinks", "value": json.dumps(["old"]),
         "value_type": "array", "confidence": 0.5},
    ]
    pool, _ = _mock_pool(rows)
    with patch("apps.moii.tools.memory_tool.get_pool", AsyncMock(return_value=pool)):
        result = await memory_get_facts({"paper_id": "u4"}, client=None)

    # setdefault 第二次同 key 不覆盖，保留最新
    assert result["facts"]["food"]["favorite_drinks"] == ["new"]
    assert result["facts_count"] == 1  # dedup 后 unique key 数


@pytest.mark.asyncio
async def test_array_value_json_decode_fallback():
    """array value 是非法 JSON → 保留原字符串不抛"""
    rows = [
        {"category": "food", "key": "favorite_snacks", "value": "not-json",
         "value_type": "array", "confidence": 0.6},
    ]
    pool, _ = _mock_pool(rows)
    with patch("apps.moii.tools.memory_tool.get_pool", AsyncMock(return_value=pool)):
        result = await memory_get_facts({"paper_id": "u5"}, client=None)

    assert result["facts"]["food"]["favorite_snacks"] == "not-json"


@pytest.mark.asyncio
async def test_empty_result():
    """无任何 fact → facts={}, count=0"""
    pool, _ = _mock_pool([])
    with patch("apps.moii.tools.memory_tool.get_pool", AsyncMock(return_value=pool)):
        result = await memory_get_facts({"paper_id": "u6"}, client=None)

    assert result["facts"] == {}
    assert result["facts_count"] == 0
    assert result["paper_id"] == "u6"
