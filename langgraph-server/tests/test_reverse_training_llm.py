"""#426 反向训练 — LLM 隐式陈述句分类器单测。

测试用 mock LLM 隔离，不调真模型。覆盖：
- fast_path skip（短消息 / 问句 / billing / fault / greeting）
- confidence 阈值过滤
- 白名单外 key 拒绝
- JSON 解析失败容错
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from engine.reverse_training_llm import (
    CONFIDENCE_THRESHOLD,
    _should_skip_llm,
    classify_implicit_preference,
)


# ── fast-path skip ────────────────────────────────────

def test_skip_short_message():
    assert _should_skip_llm("好") is True
    assert _should_skip_llm("嗯") is True


def test_skip_billing_pattern():
    assert _should_skip_llm("我还有多少钱") is True


def test_skip_fault_pattern():
    assert _should_skip_llm("电脑卡了") is True


def test_skip_greeting():
    assert _should_skip_llm("你好") is True
    assert _should_skip_llm("hello") is True


def test_skip_question_mark():
    assert _should_skip_llm("有什么吃的?") is True
    assert _should_skip_llm("你能记住吗？") is True


def test_no_skip_preference_statement():
    """偏好声明应过 fast-path → 进 LLM"""
    assert _should_skip_llm("我超爱吃辣条这种火爆零食") is False
    assert _should_skip_llm("我经常通宵打游戏") is False


# ── classify_implicit_preference ──────────────────────

def _fake_llm_response(payload: dict):
    """构造 LLM 响应 mock"""
    resp = MagicMock()
    resp.content = json.dumps(payload)
    llm_mock = AsyncMock()
    llm_mock.ainvoke.return_value = resp
    return llm_mock


@pytest.mark.asyncio
async def test_classify_skip_returns_no_preference():
    """fast-path skip 不调 LLM"""
    get_llm_mock = AsyncMock()
    with patch("engine.reverse_training_llm.get_llm", get_llm_mock):
        is_pref, facts = await classify_implicit_preference("你好")
    assert is_pref is False
    assert facts == []
    get_llm_mock.assert_not_called()


@pytest.mark.asyncio
async def test_classify_positive_with_high_confidence():
    """高 confidence 偏好声明 → 抽 facts 写入"""
    payload = {
        "is_preference": True,
        "confidence": 0.9,
        "facts": [
            {"category": "food", "key": "taste_pref", "value": ["辣"], "value_type": "array"}
        ],
    }
    llm_mock = _fake_llm_response(payload)
    with patch("engine.reverse_training_llm.get_llm", AsyncMock(return_value=llm_mock)):
        is_pref, facts = await classify_implicit_preference("我超爱吃辣的食物")
    assert is_pref is True
    assert len(facts) == 1
    assert facts[0].category == "food"
    assert facts[0].key == "taste_pref"
    # [MOII-365 C] LLM 隐式判定属于"系统推测"，source=inferred 而非 explicit_user
    # （区别于 regex 触发词 "记住X" 命中的用户主动声明）
    assert facts[0].source == "inferred"


@pytest.mark.asyncio
async def test_classify_low_confidence_rejected():
    """confidence 不达标 → 拒写"""
    payload = {
        "is_preference": True,
        "confidence": 0.5,  # < threshold 0.85
        "facts": [
            {"category": "food", "key": "taste_pref", "value": ["甜"], "value_type": "array"}
        ],
    }
    llm_mock = _fake_llm_response(payload)
    with patch("engine.reverse_training_llm.get_llm", AsyncMock(return_value=llm_mock)):
        is_pref, facts = await classify_implicit_preference("可能我喜欢甜的吧")
    assert is_pref is False
    assert facts == []


@pytest.mark.asyncio
async def test_classify_not_preference_rejected():
    """LLM 判断 is_preference=False → 拒写"""
    payload = {"is_preference": False, "confidence": 0, "facts": []}
    llm_mock = _fake_llm_response(payload)
    with patch("engine.reverse_training_llm.get_llm", AsyncMock(return_value=llm_mock)):
        is_pref, facts = await classify_implicit_preference("今天天气真好")
    assert is_pref is False


@pytest.mark.asyncio
async def test_classify_out_of_whitelist_key_filtered():
    """LLM 抽到白名单外 (category, key) → 过滤掉"""
    payload = {
        "is_preference": True,
        "confidence": 0.95,
        "facts": [
            {"category": "weather", "key": "favorite_season", "value": "summer", "value_type": "string"},
            {"category": "food", "key": "taste_pref", "value": ["辣"], "value_type": "array"},
        ],
    }
    llm_mock = _fake_llm_response(payload)
    with patch("engine.reverse_training_llm.get_llm", AsyncMock(return_value=llm_mock)):
        is_pref, facts = await classify_implicit_preference("我喜欢夏天，也爱吃辣")
    # 只保留白名单内的
    assert len(facts) == 1
    assert facts[0].key == "taste_pref"


@pytest.mark.asyncio
async def test_classify_malformed_json_returns_empty():
    """LLM 返回非法 JSON → 容错返回 (False, [])"""
    resp = MagicMock()
    resp.content = "not valid json {{{"
    llm_mock = AsyncMock()
    llm_mock.ainvoke.return_value = resp
    with patch("engine.reverse_training_llm.get_llm", AsyncMock(return_value=llm_mock)):
        is_pref, facts = await classify_implicit_preference("我喜欢这种东西吧也许")
    assert is_pref is False
    assert facts == []


@pytest.mark.asyncio
async def test_classify_llm_exception_returns_empty():
    """LLM 调用本身抛异常 → 容错不阻断主流程"""
    with patch(
        "engine.reverse_training_llm.get_llm",
        AsyncMock(side_effect=RuntimeError("llm timeout")),
    ):
        is_pref, facts = await classify_implicit_preference("我喜欢这个那个")
    assert is_pref is False
    assert facts == []


def test_confidence_threshold_is_reasonable():
    """threshold 不应太低（小于 0.7 容易污染 facts）也不应太高（>=1 几乎不写入）"""
    assert 0.7 <= CONFIDENCE_THRESHOLD < 1.0
