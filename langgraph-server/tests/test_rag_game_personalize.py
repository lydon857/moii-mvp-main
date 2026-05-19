"""[Q9 #498] game RAG 画像驱动 query 改写 + chunk 重排单测

承接 D2 #495 / #131 的 _inject_*_prefs 模式 — Q9 把 game RAG 也接上
user_memory（main_games / preferred_genres），让 A 偏好 FPS 与 B 偏好 ARPG
的 Top-3 推荐显著不同。

运行：
    cd langgraph-server
    python -m pytest tests/test_rag_game_personalize.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest


# ── dispatcher: _format_game_prefs / _extract_game_lists / _inject_game_prefs


def test_format_game_prefs_empty():
    from engine.nodes.dispatcher import _format_game_prefs
    assert _format_game_prefs({}) == ""
    assert _format_game_prefs({"food": {"taste_pref": "辣"}}) == ""  # 无 game


def test_format_game_prefs_basic():
    from engine.nodes.dispatcher import _format_game_prefs
    facts = {"game": {
        "main_game": "CS2",
        "played_games": ["CS2", "APEX", "Valorant"],
        "preferred_genre": ["FPS", "MOBA"],
    }}
    out = _format_game_prefs(facts)
    assert "主玩: CS2" in out
    assert "玩过: CS2、APEX、Valorant" in out
    assert "偏好类型: FPS、MOBA" in out


def test_format_game_prefs_a_vs_b_different():
    """验收红线: A FPS 主玩 CS2 vs B ARPG 主玩原神 → prefs_text 完全不同"""
    from engine.nodes.dispatcher import _format_game_prefs
    a = _format_game_prefs({"game": {"main_game": "CS2", "preferred_genre": ["FPS"]}})
    b = _format_game_prefs({"game": {"main_game": "原神", "preferred_genre": ["ARPG"]}})
    assert a != b
    assert "CS2" in a and "CS2" not in b
    assert "原神" in b and "原神" not in a


def test_extract_game_lists_empty():
    from engine.nodes.dispatcher import _extract_game_lists
    assert _extract_game_lists({}) == ([], [])


def test_extract_game_lists_dedup_main_and_played():
    from engine.nodes.dispatcher import _extract_game_lists
    facts = {"game": {
        "main_game": "CS2",
        "played_games": ["CS2", "APEX", "Valorant"],
        "preferred_genre": ["FPS"],
    }}
    main_games, genres = _extract_game_lists(facts)
    # CS2 在 main 和 played 各一次，去重保序
    assert main_games == ["CS2", "APEX", "Valorant"]
    assert genres == ["FPS"]


def test_extract_game_lists_str_to_list():
    from engine.nodes.dispatcher import _extract_game_lists
    facts = {"game": {"main_game": "原神", "preferred_genre": "ARPG"}}
    main_games, genres = _extract_game_lists(facts)
    assert main_games == ["原神"]
    assert genres == ["ARPG"]


@pytest.mark.asyncio
async def test_inject_game_prefs_empty_paper_id():
    from engine.nodes.dispatcher import _inject_game_prefs
    ctx = {"foo": "bar"}
    assert await _inject_game_prefs(ctx, None) == ctx
    assert await _inject_game_prefs(ctx, "") == ctx


@pytest.mark.asyncio
async def test_inject_game_prefs_writes_fields():
    from engine.nodes.dispatcher import _inject_game_prefs
    facts = {"game": {"main_game": "CS2", "played_games": ["CS2", "APEX"], "preferred_genre": ["FPS"]}}
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(return_value={"success": True, "data": {"facts": facts}}),
    ):
        out = await _inject_game_prefs({"paper_id": "u1", "site_id": "s1"}, "u1")
    assert "user_game_prefs" in out
    assert out["_user_main_games"] == ["CS2", "APEX"]
    assert out["_user_preferred_genres"] == ["FPS"]
    # 原 context 保留
    assert out["paper_id"] == "u1"
    assert out["site_id"] == "s1"


@pytest.mark.asyncio
async def test_inject_game_prefs_no_op_when_empty_facts():
    from engine.nodes.dispatcher import _inject_game_prefs
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(return_value={"success": True, "data": {"facts": {}}}),
    ):
        out = await _inject_game_prefs({"paper_id": "u2"}, "u2")
    assert "user_game_prefs" not in out
    assert "_user_main_games" not in out


@pytest.mark.asyncio
async def test_inject_game_prefs_no_op_when_no_game_category():
    from engine.nodes.dispatcher import _inject_game_prefs
    with patch(
        "engine.tool_registry.execute_tool",
        AsyncMock(return_value={"success": True, "data": {"facts": {"food": {"taste_pref": "辣"}}}}),
    ):
        out = await _inject_game_prefs({"paper_id": "u3"}, "u3")
    assert "user_game_prefs" not in out


# ── base.py: _personalize_game_query ───────────────────────────


def test_personalize_query_empty_keys_noop():
    from apps.moii.agents.base import _personalize_game_query
    assert _personalize_game_query("推荐个游戏", [], []) == "推荐个游戏"


def test_personalize_query_adds_main_games():
    from apps.moii.agents.base import _personalize_game_query
    out = _personalize_game_query("推荐个游戏", ["CS2", "APEX"], [])
    assert "主玩 CS2 APEX" in out
    assert out.startswith("推荐个游戏")


def test_personalize_query_adds_genres():
    from apps.moii.agents.base import _personalize_game_query
    out = _personalize_game_query("推荐个游戏", [], ["FPS"])
    assert "喜欢 FPS" in out


def test_personalize_query_combined():
    from apps.moii.agents.base import _personalize_game_query
    out = _personalize_game_query("推荐个游戏", ["CS2"], ["FPS"])
    assert "CS2" in out
    assert "FPS" in out


def test_personalize_query_skip_if_already_mentioned():
    """query 已含 main_game → 不再拼 (避免 noise)"""
    from apps.moii.agents.base import _personalize_game_query
    out = _personalize_game_query("我想玩 CS2 类游戏", ["CS2"], [])
    assert out == "我想玩 CS2 类游戏"


def test_personalize_query_truncates_main_games():
    """main_games 多于 3 个时截前 3 个，避免 LightRAG 500 字符截断"""
    from apps.moii.agents.base import _personalize_game_query
    out = _personalize_game_query("推荐", ["A", "B", "C", "D", "E"], [])
    assert "A B C" in out
    assert "D" not in out
    assert "E" not in out


# ── base.py: _rerank_game_chunks ───────────────────────────────


def test_rerank_empty_chunks():
    from apps.moii.agents.base import _rerank_game_chunks
    assert _rerank_game_chunks([], ["CS2"], []) == []


def test_rerank_empty_keys_noop():
    from apps.moii.agents.base import _rerank_game_chunks
    chunks = [{"content": "原神", "source": "x.md"}, {"content": "CS2", "source": "y.md"}]
    assert _rerank_game_chunks(chunks, [], []) == chunks


def test_rerank_main_game_hits_first():
    from apps.moii.agents.base import _rerank_game_chunks
    chunks = [
        {"content": "原神攻略", "source": "yuanshen.md"},
        {"content": "CS2 配合战术", "source": "cs2.md"},
        {"content": "永劫无间装备", "source": "naraka.md"},
    ]
    out = _rerank_game_chunks(chunks, ["CS2"], [])
    assert out[0]["source"] == "cs2.md"
    # 其他保持原序
    assert out[1]["source"] in ("yuanshen.md", "naraka.md")


def test_rerank_genre_hits_after_main():
    """main_game 命中得 +10；genre 命中得 +1。main 优先于 genre。"""
    from apps.moii.agents.base import _rerank_game_chunks
    chunks = [
        {"content": "FPS 入门", "source": "fps.md"},        # genre +1
        {"content": "CS2 详解", "source": "cs2.md"},          # main +10
        {"content": "原神世界", "source": "yuanshen.md"},     # 0
    ]
    out = _rerank_game_chunks(chunks, ["CS2"], ["FPS"])
    assert out[0]["source"] == "cs2.md"
    assert out[1]["source"] == "fps.md"
    assert out[2]["source"] == "yuanshen.md"


def test_rerank_stable_sort_same_score():
    """同分按原顺序"""
    from apps.moii.agents.base import _rerank_game_chunks
    chunks = [
        {"content": "X", "source": "a.md"},
        {"content": "Y", "source": "b.md"},
        {"content": "Z", "source": "c.md"},
    ]
    out = _rerank_game_chunks(chunks, ["NotHit"], [])
    assert [c["source"] for c in out] == ["a.md", "b.md", "c.md"]


def test_rerank_a_vs_b_different():
    """验收红线: A 偏好 CS2/FPS vs B 偏好原神/ARPG → 同样 12 chunks 重排后 Top-1 不同"""
    from apps.moii.agents.base import _rerank_game_chunks
    chunks = [
        {"content": "原神角色 ARPG", "source": "yuanshen.md"},
        {"content": "CS2 经济局 FPS", "source": "cs2.md"},
        {"content": "通用游戏推荐", "source": "general.md"},
    ]
    a = _rerank_game_chunks(chunks, ["CS2"], ["FPS"])
    b = _rerank_game_chunks(chunks, ["原神"], ["ARPG"])
    assert a[0]["source"] == "cs2.md"
    assert b[0]["source"] == "yuanshen.md"
    assert a[0]["source"] != b[0]["source"]
