"""[D3] dispatcher 个性化开场 8 规则单测

复活 T6 (#496)：_personalized_greeting 从 user_memory 字符串 substring 匹配 →
结构化 facts dict（demographics + food + game + style）8 规则路由。

stack on PR-A feat/d2-food-prefs（共用 _fetch_user_facts）。

运行：
    cd langgraph-server
    python -m pytest tests/test_dispatcher_greeting.py -v
"""

from __future__ import annotations

import pytest

from engine.nodes.dispatcher import _personalized_greeting


def test_empty_facts_returns_base():
    assert _personalized_greeting("你好", {}) == "你好"


def test_rule1_overnight():
    facts = {"style": {"preferred_time": "overnight"}}
    out = _personalized_greeting("你好", facts)
    assert "通宵" in out


def test_rule2_afternoon():
    facts = {"style": {"preferred_time": "afternoon"}}
    out = _personalized_greeting("你好", facts)
    assert "下午" in out


def test_rule3_favorite_drinks():
    facts = {"food": {"favorite_drinks": ["可乐", "红牛"]}}
    out = _personalized_greeting("你好", facts)
    assert "老样子来可乐" in out  # 取第一个


def test_rule3_favorite_drinks_string_fallback():
    """str 也接受（不只 list）— defensive"""
    facts = {"food": {"favorite_drinks": "可乐"}}
    out = _personalized_greeting("你好", facts)
    assert "可乐" in out


def test_rule4_main_game():
    facts = {"game": {"main_game": "CS2"}}
    out = _personalized_greeting("你好", facts)
    assert "CS2" in out


def test_rule5_male_young_overnight_red_bull():
    """男 18-24 通宵 + 没指定 favorite_drinks → 推红牛 / 通宵 hint 必出"""
    facts = {
        "demographics": {"sex": "male", "age_range": "18-24"},
        "style": {"preferred_time": "overnight"},
    }
    out = _personalized_greeting("你好", facts)
    assert "通宵" in out


def test_rule6_female_afternoon_milk_tea():
    facts = {
        "demographics": {"sex": "female"},
        "style": {"preferred_time": "afternoon"},
    }
    out = _personalized_greeting("你好", facts)
    assert "下午" in out


def test_rule7_high_account_level():
    facts = {"demographics": {"account_level": "金卡会员"}}
    out = _personalized_greeting("你好", facts)
    assert "金卡" in out


def test_rule8_area_gaming():
    facts = {"demographics": {"area_name": "电竞区"}}
    out = _personalized_greeting("你好", facts)
    assert "电竞" in out


def test_rule8_area_vip():
    facts = {"demographics": {"area_name": "VIP 包间"}}
    out = _personalized_greeting("你好", facts)
    assert "VIP" in out


def test_combined_a_vs_b_different():
    """验收红线：A vs B 同问首回复必须 tone/称呼不同"""
    facts_a = {
        "demographics": {"sex": "male", "age_range": "18-24", "account_level": "金卡会员", "area_name": "电竞区"},
        "food": {"favorite_drinks": ["可乐"]},
        "game": {"main_game": "CS2"},
        "style": {"preferred_time": "overnight"},
    }
    facts_b = {
        "demographics": {"sex": "female", "age_range": "18-24", "account_level": "银卡会员", "area_name": "VIP 包间"},
        "food": {"favorite_drinks": ["绿茶"]},
        "game": {"main_game": "原神"},
        "style": {"preferred_time": "afternoon"},
    }
    a = _personalized_greeting("你好", facts_a)
    b = _personalized_greeting("你好", facts_b)
    assert a != b
    has_a_signal = any(x in a for x in ("通宵", "可乐", "CS2", "金卡", "电竞"))
    has_b_signal = any(x in b for x in ("下午", "绿茶", "原神", "VIP"))
    assert has_a_signal and has_b_signal


def test_max_2_hints():
    """命中 ≥3 规则时最多取 2 条避免啰嗦"""
    facts = {
        "demographics": {"sex": "female", "account_level": "金卡会员", "area_name": "VIP 包间"},
        "food": {"favorite_drinks": ["奶茶"]},
        "game": {"main_game": "原神"},
        "style": {"preferred_time": "afternoon"},
    }
    out = _personalized_greeting("你好", facts)
    appended = out.replace("你好 ", "")
    # 追加段最多 2 条 hint → 最多 1 个逗号分隔
    assert appended.count("，") <= 1
