"""Codex review #121 三个 finding 的回归测试。

P1: scope 派生 from KEY_META（preferred_seat 应 local 不 syncable）
P2-a: skip regex 词组化（"我喜欢花生" 不再被字符类 false-positive skip）
P2-b: 复合任务（"记住X，再Y"）不再被 short-circuit
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import HumanMessage

from engine.nodes.dispatcher import _is_pure_memory_command
from engine.nodes.intake import _maybe_reverse_training, _scope_for_key
from engine.reverse_training_llm import _should_skip_llm


# ── Fix 1 (P1): scope 派生 ─────────────────────────────

def test_scope_for_preferred_seat_is_local():
    """preferred_seat 在 KEY_META 标 local → 必须用 local 不能 syncable"""
    assert _scope_for_key("preferred_seat") == "local"


def test_scope_for_preferred_zone_is_local():
    assert _scope_for_key("preferred_zone") == "local"


def test_scope_for_frequent_partners_is_local():
    """social.frequent_partners 也是 local"""
    assert _scope_for_key("frequent_partners") == "local"


def test_scope_for_taste_pref_is_syncable():
    """taste_pref 是 food 一般维度 → syncable"""
    assert _scope_for_key("taste_pref") == "syncable"


def test_scope_for_favorite_drinks_is_syncable():
    assert _scope_for_key("favorite_drinks") == "syncable"


def test_scope_for_unknown_key_falls_back_syncable():
    """未注册 key（如 schema 升级路径上的临时值）→ 安全默认 syncable"""
    assert _scope_for_key("nonexistent_future_key") == "syncable"


@pytest.mark.asyncio
async def test_reverse_training_preferred_seat_uses_local_scope():
    """端到端：'记住我喜欢坐 D8' 写入时 scope=local（多店隔离硬约束）"""
    state = {"messages": [HumanMessage(content="记住我喜欢坐 D8")]}
    updates: dict = {}
    save_mock = AsyncMock(return_value=1)
    with patch("engine.nodes.intake.save_facts", save_mock):
        await _maybe_reverse_training("paper-1", state, updates, site_id="store-A")
    written = save_mock.call_args.kwargs["facts"]
    seat_fact = next((f for f in written if f["key"] == "preferred_seat"), None)
    assert seat_fact is not None, "应写 preferred_seat fact"
    assert seat_fact["scope"] == "local", "preferred_seat 必须 local 不能 syncable"


# ── Fix 2 (P2-a): skip regex 词组化 ─────────────────────

def test_skip_regex_no_longer_eats_huasheng_flower():
    """'我喜欢花生' 不应被 skip — 旧字符类 [...花...] 会误命中"花"字符"""
    assert _should_skip_llm("我喜欢花生") is False
    # 应该让 LLM 看到这条偏好声明


def test_skip_regex_still_catches_real_billing_phrase():
    """整词 '多少钱' / '余额' 仍正确 skip"""
    assert _should_skip_llm("我还有多少钱") is True
    assert _should_skip_llm("查下余额") is True


def test_skip_regex_still_catches_real_fault_phrase():
    """整词 '蓝屏' / '卡了' 仍正确 skip"""
    assert _should_skip_llm("电脑蓝屏了") is True
    assert _should_skip_llm("机器卡了") is True


def test_skip_regex_passes_food_preference_with_billing_chars():
    """含 '钱' 字符但不是 billing 语义的偏好 → 不应 skip"""
    # "钱" 单字符在旧 char class 里会命中，新词组不会
    assert _should_skip_llm("我喜欢便宜的零食") is False


def test_skip_regex_passes_food_preference_with_fault_chars():
    """含 '坏' 等字符但不是 fault 语义的偏好 → 不应 skip"""
    # "坏" 在旧 char class 不命中（旧是 [蓝屏死机卡了卡顿黑屏断网坏了报障]，"坏了" 作为字符），
    # 但 "坏" 单字符在 char class 里也可能误中。词组 "坏了" 整词才命中
    assert _should_skip_llm("我喜欢坏果汁口味") is False  # 怪异但符合"喜欢偏好"句式


# ── Fix 3 (P2-b): 复合任务不 short-circuit ───────────────

def test_pure_memory_command_no_connector():
    """纯记忆指令：'记住我喜欢辣' → True"""
    assert _is_pure_memory_command("记住我喜欢辣") is True


def test_pure_memory_command_short_message():
    """空消息 / 短消息默认为纯"""
    assert _is_pure_memory_command("") is True
    assert _is_pure_memory_command("好") is True


def test_compound_with_zai_connector():
    """codex 报告的例子：'记住我喜欢辣，再推荐点零食' → 复合（非纯）"""
    assert _is_pure_memory_command("记住我喜欢辣，再推荐点零食") is False


def test_compound_with_ranhou_connector():
    """'记住我喜欢辣，然后推荐零食' → 复合"""
    assert _is_pure_memory_command("记住我喜欢辣，然后推荐零食") is False


def test_compound_with_lingwai_connector():
    assert _is_pure_memory_command("记住我喜欢辣，另外问下网费多少") is False


def test_compound_with_shunbian_connector():
    assert _is_pure_memory_command("帮我记住我喜欢辣，顺便推荐点喝的") is False


def test_compound_with_duile_connector():
    assert _is_pure_memory_command("记住我喜欢甜，对了我余额还剩多少") is False


def test_compound_with_semicolon():
    """分号也是复合分隔符"""
    assert _is_pure_memory_command("记住我喜欢辣；再来杯可乐") is False


# ── review #121 P1（feiyu 5/18）：连接词无前置标点也要识别 ───────────────

def test_compound_without_punctuation_ranhou():
    """无标点'记住我喜欢辣然后推荐点零食' → 复合（feiyu P1 case）"""
    assert _is_pure_memory_command("记住我喜欢辣然后推荐点零食") is False


def test_compound_with_space_only_ranhou():
    """空格分隔'记住我喜欢辣 然后推荐点零食' → 复合（feiyu P1 case）"""
    assert _is_pure_memory_command("记住我喜欢辣 然后推荐点零食") is False


def test_compound_without_punctuation_zai():
    """无标点'记住我喜欢辣再来杯可乐' → 复合（feiyu P1 case）"""
    assert _is_pure_memory_command("记住我喜欢辣再来杯可乐") is False


def test_compound_without_punctuation_lingwai():
    """无标点'记住我喜欢辣另外问下网费' → 复合"""
    assert _is_pure_memory_command("记住我喜欢辣另外问下网费") is False


def test_compound_without_punctuation_shunbian():
    """无标点'记住我喜欢辣顺便推荐点喝的' → 复合"""
    assert _is_pure_memory_command("记住我喜欢辣顺便推荐点喝的") is False
