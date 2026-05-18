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


# ── _extract_food_lists ────────────────────────────────────


def test_extract_food_lists_empty():
    from engine.nodes.dispatcher import _extract_food_lists
    assert _extract_food_lists({}) == ([], [])
    assert _extract_food_lists({"game": {"main_game": "CS2"}}) == ([], [])


def test_extract_food_lists_basic():
    from engine.nodes.dispatcher import _extract_food_lists
    facts = {"food": {
        "favorite_snacks": ["腰果饼干", "酸奶"],
        "favorite_drinks": ["龙井茶", "阳光橙"],
        "dislike_foods": ["麻辣王子"],
    }}
    likes, dislikes = _extract_food_lists(facts)
    assert "腰果饼干" in likes and "酸奶" in likes
    assert "龙井茶" in likes and "阳光橙" in likes
    assert dislikes == ["麻辣王子"]


def test_extract_food_lists_str_to_list():
    """str 单值自动 wrap，filter 不依赖类型分支"""
    from engine.nodes.dispatcher import _extract_food_lists
    facts = {"food": {"favorite_drinks": "可乐", "dislike_foods": "香菜"}}
    likes, dislikes = _extract_food_lists(facts)
    assert likes == ["可乐"]
    assert dislikes == ["香菜"]


def test_extract_food_lists_skips_empty():
    from engine.nodes.dispatcher import _extract_food_lists
    facts = {"food": {"favorite_snacks": [], "dislike_foods": ["香菜"], "favorite_drinks": ""}}
    likes, dislikes = _extract_food_lists(facts)
    assert likes == []
    assert dislikes == ["香菜"]


# ── _inject_food_prefs：filter 字段注入 ─────────────────────


@pytest.mark.asyncio
async def test_inject_food_prefs_writes_internal_filter_fields():
    """user_food_prefs 字符串 + _user_food_likes/_dislikes list 都要在"""
    facts = {"food": {
        "favorite_snacks": ["腰果饼干"],
        "dislike_foods": ["麻辣王子"],
        "taste_pref": ["清淡"],
    }}
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(return_value={"success": True, "data": {"facts": facts}}),
    ):
        out = await _inject_food_prefs({"paper_id": "u1"}, "u1")
    assert "user_food_prefs" in out
    assert out["_user_food_likes"] == ["腰果饼干"]
    assert out["_user_food_dislikes"] == ["麻辣王子"]


# ── _filter_food_by_prefs（base.py 工具结果硬过滤）────────


def test_filter_food_by_prefs_empty_keys_noop():
    from apps.moii.agents.base import _filter_food_by_prefs
    r = {"data": {"data": [{"goods_name": "麻辣王子73g"}]}}
    assert _filter_food_by_prefs(r, [], []) is r


def test_filter_food_by_prefs_removes_dislike_substring():
    from apps.moii.agents.base import _filter_food_by_prefs
    r = {"data": {"data": [
        {"goods_name": "麻辣王子73g", "sale_price": "6元"},
        {"goods_name": "牛筋传说", "sale_price": "2元"},
        {"goods_name": "杨记泡椒凤爪", "sale_price": "3元"},
        {"goods_name": "腰果饼干108g", "sale_price": "5元"},
    ]}}
    out = _filter_food_by_prefs(r, [], ["麻辣王子", "杨记泡椒凤爪"])
    names = [x["goods_name"] for x in out["data"]["data"]]
    assert "麻辣王子73g" not in names
    assert "杨记泡椒凤爪" not in names
    assert "牛筋传说" in names
    assert "腰果饼干108g" in names


def test_filter_food_by_prefs_likes_sorted_first():
    from apps.moii.agents.base import _filter_food_by_prefs
    r = {"data": {"data": [
        {"goods_name": "牛筋传说"},
        {"goods_name": "腰果饼干108g"},
        {"goods_name": "矿泉水"},
        {"goods_name": "阳光橙"},
    ]}}
    out = _filter_food_by_prefs(r, ["腰果饼干", "阳光橙"], [])
    names = [x["goods_name"] for x in out["data"]["data"]]
    # likes 项排前两
    assert names[0] in ("腰果饼干108g", "阳光橙")
    assert names[1] in ("腰果饼干108g", "阳光橙")


def test_filter_food_by_prefs_filter_and_sort_combined():
    from apps.moii.agents.base import _filter_food_by_prefs
    r = {"data": {"data": [
        {"goods_name": "麻辣王子73g"},      # dislike → 剔
        {"goods_name": "牛筋传说"},         # 不动
        {"goods_name": "腰果饼干108g"},     # like → 前
        {"goods_name": "杨记泡椒凤爪"},      # dislike → 剔
        {"goods_name": "阳光橙500ml"},      # like → 前
    ]}}
    out = _filter_food_by_prefs(r, ["腰果饼干", "阳光橙"], ["麻辣王子", "杨记泡椒凤爪"])
    names = [x["goods_name"] for x in out["data"]["data"]]
    assert names == ["腰果饼干108g", "阳光橙500ml", "牛筋传说"]


def test_filter_food_by_prefs_preserves_structure():
    """非 goods_name 字段 / 嵌套 data 保留原结构"""
    from apps.moii.agents.base import _filter_food_by_prefs
    r = {
        "success": True,
        "data": {
            "code": 200,
            "msg": "ok",
            "data": [{"goods_name": "麻辣王子73g"}, {"goods_name": "牛筋传说"}],
        },
    }
    out = _filter_food_by_prefs(r, [], ["麻辣王子"])
    assert out["success"] is True
    assert out["data"]["code"] == 200
    assert out["data"]["msg"] == "ok"
    assert [x["goods_name"] for x in out["data"]["data"]] == ["牛筋传说"]
