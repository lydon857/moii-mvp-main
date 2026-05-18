"""[D4] _facts_to_summary allow-list 接 4 demographics keys 回归测

PR #96 自审：T1 落库的 4 demographics keys（sex/age_range/account_level/area_name）
allow-list 漏掉 → chat 拉不到画像。本测试覆盖修复 + 不破坏 legacy 7 key。

运行：
    cd langgraph-server
    python -m pytest tests/test_facts_to_summary_d4.py -v
"""

from __future__ import annotations

from engine.nodes.intake import _facts_to_summary


def _make_facts(*kv_pairs):
    """构造 _facts_to_summary 入参格式：{category: [{key, value, ...}, ...]}"""
    out: dict = {}
    for cat, key, val in kv_pairs:
        out.setdefault(cat, []).append({"key": key, "value": val})
    return out


# ── D4 新增：4 demographics keys ─────────────────────────


def test_demographics_sex():
    facts = _make_facts(("demographics", "sex", "male"))
    assert "性别: male" in _facts_to_summary(facts)


def test_demographics_age_range():
    facts = _make_facts(("demographics", "age_range", "25-34"))
    assert "年龄段: 25-34" in _facts_to_summary(facts)


def test_demographics_account_level():
    facts = _make_facts(("demographics", "account_level", "金卡会员"))
    assert "会员等级: 金卡会员" in _facts_to_summary(facts)


def test_demographics_area_name():
    """area_name = 用户上机所在区域（普通区/电竞区/VIP 区/楼层），不是城市地址"""
    facts = _make_facts(("demographics", "area_name", "电竞区"))
    assert "上机区域: 电竞区" in _facts_to_summary(facts)


def test_demographics_all_four_combined():
    """4 key 都填 → 4 段全出现"""
    facts = _make_facts(
        ("demographics", "sex", "female"),
        ("demographics", "age_range", "18-24"),
        ("demographics", "account_level", "银卡会员"),
        ("demographics", "area_name", "VIP 区"),
    )
    s = _facts_to_summary(facts)
    assert "性别: female" in s
    assert "年龄段: 18-24" in s
    assert "会员等级: 银卡会员" in s
    assert "上机区域: VIP 区" in s


# ── 回归：legacy 7 key 不破坏 ──────────────────────────


def test_legacy_played_games_array_join():
    facts = _make_facts(("game", "played_games", ["CS2", "APEX"]))
    assert "常玩: CS2、APEX" in _facts_to_summary(facts)


def test_legacy_favorite_drinks():
    facts = _make_facts(("food", "favorite_drinks", "可乐"))
    assert "爱喝: 可乐" in _facts_to_summary(facts)


def test_legacy_membership_tier():
    facts = _make_facts(("spending", "membership_tier", "VIP3"))
    assert "会员: VIP3" in _facts_to_summary(facts)


def test_mixed_demographics_and_legacy():
    """demographics 跟 legacy keys 混合 → 都出现 + 用 ； 分隔"""
    facts = _make_facts(
        ("demographics", "sex", "male"),
        ("food", "favorite_drinks", "啤酒"),
        ("game", "played_games", ["CS2"]),
    )
    s = _facts_to_summary(facts)
    parts = s.split("；")
    assert len(parts) == 3
    assert "性别: male" in s
    assert "爱喝: 啤酒" in s
    assert "常玩: CS2" in s


def test_empty_facts():
    assert _facts_to_summary({}) == ""


def test_unknown_key_skipped():
    """不在 allow-list 里的 key → 不输出（不破坏现有过滤行为）"""
    facts = _make_facts(("food", "some_unknown_key", "x"))
    assert _facts_to_summary(facts) == ""


def test_empty_value_skipped():
    """value 为空 → 不输出"""
    facts = _make_facts(("demographics", "sex", ""))
    assert _facts_to_summary(facts) == ""
