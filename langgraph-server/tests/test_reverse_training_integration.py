"""#426 反向训练 — intake + dispatcher 集成单测。

覆盖：
- intake 检测触发 + 调 save_facts + 写 state.explicit_memory_written
- intake regex miss + LLM 命中 → 也写
- 匿名用户（无 paper_id）→ 不写
- dispatcher 检测 explicit_memory_written → short-circuit 返回确认
- 确认话术包含 facts 关键词
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import HumanMessage

from engine.nodes.dispatcher import _build_reverse_training_confirmation, dispatcher_node
from engine.nodes.intake import _maybe_reverse_training, _serialize_value
from engine.reverse_training import ExtractedFact


# ── _build_reverse_training_confirmation ────────────────

def test_confirmation_taste_pref():
    facts = [{"category": "food", "key": "taste_pref",
              "value": json.dumps(["辣", "甜"]), "value_type": "array"}]
    ack = _build_reverse_training_confirmation(facts)
    assert "已记下" in ack
    assert "辣" in ack and "甜" in ack
    assert "味" in ack  # taste_pref 后缀


def test_confirmation_favorite_drinks():
    facts = [{"category": "food", "key": "favorite_drinks",
              "value": json.dumps(["可乐", "红牛"]), "value_type": "array"}]
    ack = _build_reverse_training_confirmation(facts)
    assert "喜欢喝" in ack and "可乐" in ack and "红牛" in ack


def test_confirmation_preferred_time_overnight():
    facts = [{"category": "style", "key": "preferred_time",
              "value": "overnight", "value_type": "string"}]
    ack = _build_reverse_training_confirmation(facts)
    assert "通宵" in ack


def test_confirmation_main_game():
    facts = [{"category": "game", "key": "main_game",
              "value": "LOL", "value_type": "string"}]
    ack = _build_reverse_training_confirmation(facts)
    assert "LOL" in ack


def test_confirmation_empty_returns_generic():
    assert _build_reverse_training_confirmation([]) == "好的，已记下~"


def test_confirmation_unknown_key_fallback():
    """未知 key → fallback 不抛"""
    facts = [{"category": "x", "key": "unknown_key", "value": "v", "value_type": "string"}]
    ack = _build_reverse_training_confirmation(facts)
    assert "unknown_key" in ack  # fallback 把 category.key 字面展示


# ── _serialize_value ──────────────────────────────────

def test_serialize_array_value():
    assert _serialize_value(["辣"], "array") == json.dumps(["辣"], ensure_ascii=False)
    assert _serialize_value(["辣", "甜"], "array") == json.dumps(["辣", "甜"], ensure_ascii=False)


def test_serialize_single_value_to_array():
    assert _serialize_value("辣", "array") == json.dumps(["辣"], ensure_ascii=False)


def test_serialize_string_passthrough():
    assert _serialize_value("overnight", "string") == "overnight"


# ── _maybe_reverse_training (intake) ───────────────────

@pytest.mark.asyncio
async def test_reverse_training_regex_hit_writes_facts():
    """触发词 + regex 抽到 → save_facts 被调 + updates 加 explicit_memory_written"""
    state = {"messages": [HumanMessage(content="记住我喜欢辣")]}
    updates: dict = {}
    save_mock = AsyncMock(return_value=1)
    with patch("engine.nodes.intake.save_facts", save_mock):
        await _maybe_reverse_training("paper-1", state, updates, site_id="")
    save_mock.assert_called_once()
    assert updates.get("reverse_trained") is True
    assert len(updates.get("explicit_memory_written", [])) == 1
    assert updates["explicit_memory_written"][0]["key"] == "taste_pref"


@pytest.mark.asyncio
async def test_reverse_training_no_trigger_tries_llm():
    """无触发词 → LLM 试图判定"""
    state = {"messages": [HumanMessage(content="我超爱通宵打游戏不睡觉")]}
    updates: dict = {}
    llm_facts = [ExtractedFact(
        category="style", key="preferred_time",
        value="overnight", value_type="string",
        source="explicit_user",
    )]
    save_mock = AsyncMock(return_value=1)
    classify_mock = AsyncMock(return_value=(True, llm_facts))
    with patch("engine.reverse_training_llm.classify_implicit_preference", classify_mock), \
         patch("engine.nodes.intake.save_facts", save_mock):
        await _maybe_reverse_training("paper-1", state, updates, site_id="")
    classify_mock.assert_called_once()
    save_mock.assert_called_once()
    assert updates.get("reverse_trained") is True


@pytest.mark.asyncio
async def test_reverse_training_trigger_no_facts_does_not_save():
    """触发词命中但抽不到 facts → 不写"""
    state = {"messages": [HumanMessage(content="记住我家有只猫")]}
    updates: dict = {}
    save_mock = AsyncMock(return_value=0)
    with patch("engine.nodes.intake.save_facts", save_mock):
        await _maybe_reverse_training("paper-1", state, updates, site_id="")
    save_mock.assert_not_called()
    assert "reverse_trained" not in updates


@pytest.mark.asyncio
async def test_reverse_training_no_message_noop():
    state = {"messages": []}
    updates: dict = {}
    save_mock = AsyncMock()
    with patch("engine.nodes.intake.save_facts", save_mock):
        await _maybe_reverse_training("paper-1", state, updates, site_id="")
    save_mock.assert_not_called()


# ── dispatcher short-circuit ──────────────────────────

@pytest.mark.asyncio
async def test_dispatcher_short_circuits_on_explicit_memory():
    """state.explicit_memory_written 非空 → dispatcher 直接返 ack，不调 skill"""
    state = {
        "messages": [HumanMessage(content="记住我喜欢辣")],
        "intent": "faq",
        "explicit_memory_written": [{
            "category": "food", "key": "taste_pref",
            "value": json.dumps(["辣"]), "value_type": "array",
        }],
        "paper_id": "p1", "machine_id": "", "site_id": "", "user_memory": "",
        "auth_level": "identified", "input_modality": "text",
    }
    out = await dispatcher_node(state)
    assert "agent_results" in out
    assert len(out["agent_results"]) == 1
    assert out["agent_results"][0]["intent"] == "reverse_training_ack"
    assert "已记下" in out["agent_results"][0]["result"]["answer"]
    assert "辣" in out["agent_results"][0]["result"]["answer"]
