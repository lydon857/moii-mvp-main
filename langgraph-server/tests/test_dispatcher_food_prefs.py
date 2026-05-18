"""[D2] dispatcher food 画像注入单测

复活 T4 (#495)：food skill 接 user_memory 过滤+排序。
实现：dispatcher 在调 food agent 前从 memory.get_facts 拿 food category
facts → 拼 user_food_prefs 注入 context → base.py 自动拼到 prompt 的
[上下文信息]段 → food agent LLM 读到偏好。

运行：
    cd langgraph-server
    python -m pytest tests/test_dispatcher_food_prefs.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from engine.nodes.dispatcher import (
    _fetch_user_facts,
    _format_food_prefs,
    _inject_food_prefs,
)


# ── _format_food_prefs ─────────────────────────────────────


def test_format_food_prefs_empty():
    assert _format_food_prefs({}) == ""
    assert _format_food_prefs({"game": {"main_game": "CS2"}}) == ""  # 无 food


def test_format_food_prefs_basic():
    facts = {"food": {
        "taste_pref": ["辣"],
        "favorite_drinks": ["可乐", "红牛"],
        "dislike_foods": ["香菜"],
    }}
    out = _format_food_prefs(facts)
    assert "口味偏好: 辣" in out
    assert "爱喝: 可乐、红牛" in out
    assert "不喜欢: 香菜" in out


def test_format_food_prefs_string_value():
    """单值 str 也支持（不只 list）"""
    facts = {"food": {"taste_pref": "辣"}}
    out = _format_food_prefs(facts)
    assert "口味偏好: 辣" in out


def test_format_food_prefs_skips_empty():
    """空 value key 跳过"""
    facts = {"food": {"taste_pref": "", "favorite_drinks": ["可乐"]}}
    out = _format_food_prefs(facts)
    assert "口味偏好" not in out
    assert "爱喝: 可乐" in out


def test_format_food_prefs_a_vs_b_different():
    """验收红线: A 喜辣 vs B 清淡 → user_food_prefs 内容不同"""
    facts_a = {"food": {"taste_pref": ["辣"], "favorite_snacks": ["牛肉", "鸡胸"]}}
    facts_b = {"food": {"taste_pref": ["清淡"], "favorite_snacks": ["沙拉", "燕麦"]}}
    a = _format_food_prefs(facts_a)
    b = _format_food_prefs(facts_b)
    assert a != b
    assert "辣" in a and "辣" not in b
    assert "清淡" in b and "清淡" not in a


# ── _fetch_user_facts ──────────────────────────────────────


@pytest.mark.asyncio
async def test_fetch_user_facts_empty_paper_id():
    assert await _fetch_user_facts(None) == {}
    assert await _fetch_user_facts("") == {}


@pytest.mark.asyncio
async def test_fetch_user_facts_exception_returns_empty():
    """DB 异常不抛 → no-op safe（不阻塞主流程）"""
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(side_effect=Exception("boom")),
    ):
        assert await _fetch_user_facts("u1") == {}


@pytest.mark.asyncio
async def test_fetch_user_facts_unwraps_data():
    """memory.get_facts 返 {success, data: {facts: {...}}} → 提 facts"""
    expected = {"food": {"taste_pref": ["辣"]}}
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(return_value={"success": True, "data": {"facts": expected}}),
    ):
        out = await _fetch_user_facts("u1")
    assert out == expected


@pytest.mark.asyncio
async def test_fetch_user_facts_tool_failure_returns_empty():
    """memory.get_facts 返 success=False → 返 {}"""
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(return_value={"success": False, "error": "未知工具"}),
    ):
        assert await _fetch_user_facts("u1") == {}


# ── _inject_food_prefs ────────────────────────────────────


@pytest.mark.asyncio
async def test_inject_food_prefs_no_paper_id_returns_original_context():
    ctx = {"foo": "bar"}
    out = await _inject_food_prefs(ctx, None)
    assert out == ctx
    out2 = await _inject_food_prefs(ctx, "")
    assert out2 == ctx


@pytest.mark.asyncio
async def test_inject_food_prefs_injects_when_facts_exist():
    facts = {"food": {"taste_pref": ["辣"], "favorite_drinks": ["可乐"]}}
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(return_value={"success": True, "data": {"facts": facts}}),
    ):
        ctx = {"paper_id": "u1", "site_id": "s1"}
        out = await _inject_food_prefs(ctx, "u1")
    assert "user_food_prefs" in out
    assert "辣" in out["user_food_prefs"]
    assert "可乐" in out["user_food_prefs"]
    # 原 context 字段保留
    assert out["paper_id"] == "u1"
    assert out["site_id"] == "s1"


@pytest.mark.asyncio
async def test_inject_food_prefs_no_op_when_facts_empty():
    """facts 空 → 不加 user_food_prefs 字段，返原 context"""
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(return_value={"success": True, "data": {"facts": {}}}),
    ):
        ctx = {"paper_id": "u2"}
        out = await _inject_food_prefs(ctx, "u2")
    assert "user_food_prefs" not in out


@pytest.mark.asyncio
async def test_inject_food_prefs_no_op_when_no_food_category():
    """facts 有但只有 game/style 无 food → 不注入"""
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(return_value={"success": True, "data": {"facts": {"game": {"main_game": "CS2"}}}}),
    ):
        ctx = {"paper_id": "u3"}
        out = await _inject_food_prefs(ctx, "u3")
    assert "user_food_prefs" not in out


@pytest.mark.asyncio
async def test_inject_food_prefs_tool_failure_returns_original():
    """memory.get_facts 失败 → 不阻塞，返原 context"""
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(side_effect=RuntimeError("DB down")),
    ):
        ctx = {"paper_id": "u4"}
        out = await _inject_food_prefs(ctx, "u4")
    assert out == ctx
    assert "user_food_prefs" not in out
