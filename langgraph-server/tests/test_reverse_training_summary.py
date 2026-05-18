"""#426 反向训练 — _facts_to_summary 把 taste_pref / dislike_foods / main_game 等
新增写入 key 序列化进 user_memory 摘要字符串，让 LLM prompt 能看到。

food skill prompt 已经加段引导：看到「口味偏好: 辣」等 → 优先匹配辣味商品。
本测试验证序列化层 deterministic — LLM 真实利用情况由 e2e 测试覆盖。
"""

from __future__ import annotations

from engine.nodes.intake import _facts_to_summary


def _fact(key: str, value, category: str = "food") -> dict:
    return {"key": key, "value": value, "category": category}


def test_summary_includes_taste_pref():
    """新增 taste_pref 应出现在 user_memory 摘要里"""
    facts = {"food": [_fact("taste_pref", ["辣", "麻"])]}
    summary = _facts_to_summary(facts)
    assert "口味偏好" in summary
    assert "辣" in summary and "麻" in summary


def test_summary_includes_dislike_foods():
    """新增 dislike_foods 应出现"""
    facts = {"food": [_fact("dislike_foods", ["花生", "海鲜"])]}
    summary = _facts_to_summary(facts)
    assert "不爱" in summary
    assert "花生" in summary and "海鲜" in summary


def test_summary_includes_main_game():
    """新增 main_game key 应序列化为'主玩: X'"""
    facts = {"game": [_fact("main_game", "LOL", category="game")]}
    summary = _facts_to_summary(facts)
    assert "主玩" in summary and "LOL" in summary


def test_summary_existing_keys_still_work():
    """既有 favorite_drinks / favorite_snacks / preferred_time 不应被 regress"""
    facts = {
        "food": [
            _fact("favorite_drinks", ["可乐", "红牛"]),
            _fact("favorite_snacks", ["薯片"]),
        ],
        "style": [_fact("preferred_time", "overnight", category="style")],
    }
    summary = _facts_to_summary(facts)
    assert "爱喝" in summary and "可乐" in summary
    assert "爱吃" in summary and "薯片" in summary
    assert "偏好时段" in summary


def test_summary_combined_fact_set():
    """多种 facts 组合 → 用「；」分隔"""
    facts = {
        "food": [
            _fact("taste_pref", ["辣"]),
            _fact("favorite_drinks", ["红牛"]),
            _fact("dislike_foods", ["花生"]),
        ],
        "game": [_fact("main_game", "LOL", category="game")],
    }
    summary = _facts_to_summary(facts)
    parts = summary.split("；")
    # 至少 4 段（taste / drinks / dislike / game）
    assert len(parts) >= 4
    assert all(p.strip() for p in parts)


def test_summary_empty_facts_returns_empty():
    assert _facts_to_summary({}) == ""


def test_summary_skip_unknown_key():
    """未知 key 不应进 summary（防 enum 扩展时摘要乱）"""
    facts = {"food": [_fact("unknown_future_key", "value")]}
    summary = _facts_to_summary(facts)
    assert summary == ""  # unknown key 不映射 → 整体空
