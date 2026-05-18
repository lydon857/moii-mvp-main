"""#426 反向训练 — regex 触发词识别 + entity 抽取单测。

覆盖：
- detect_trigger 5+ 触发模式
- detect_trigger 边界 case（句中"记住"不触发）
- extract_facts 各 enum key 抽取
- parse_reverse_training 端到端
- 多偏好同句抽取
"""

from __future__ import annotations

from engine.reverse_training import (
    detect_trigger,
    extract_facts,
    parse_reverse_training,
)


# ── detect_trigger ────────────────────────────────────

def test_detect_basic_remember():
    triggered, content = detect_trigger("记住我喜欢辣")
    assert triggered is True
    assert content == "我喜欢辣"


def test_detect_polite_remember():
    for msg in ["请记住我喜欢甜", "请你记住我喜欢甜", "你记住我喜欢甜"]:
        triggered, content = detect_trigger(msg)
        assert triggered is True, f"应触发: {msg}"
        assert content == "我喜欢甜"


def test_detect_help_remember():
    triggered, content = detect_trigger("帮我记一下我喜欢喝红牛")
    assert triggered is True
    assert "红牛" in content


def test_detect_remember_with_de():
    triggered, content = detect_trigger("请记得我不能吃辣条")
    assert triggered is True
    assert "辣条" in content


def test_detect_english_remember():
    triggered, content = detect_trigger("remember I like 可乐")
    assert triggered is True
    assert "可乐" in content


def test_no_trigger_mid_sentence():
    """'你记住我说的话' — '记住'在句中作宾语，不该触发"""
    triggered, _ = detect_trigger("你别忘了我让你记住我说的话")
    assert triggered is False


def test_no_trigger_for_empty():
    assert detect_trigger("") == (False, "")
    assert detect_trigger("   ") == (False, "")


def test_no_trigger_for_pure_greeting():
    triggered, _ = detect_trigger("你好")
    assert triggered is False


def test_no_trigger_empty_content_after():
    """触发词后没实质内容（'记住'裸说）不触发"""
    triggered, _ = detect_trigger("记住")
    assert triggered is False


# ── extract_facts: 各 enum key ────────────────────────

def test_extract_taste_pref_spicy():
    facts = extract_facts("我喜欢辣")
    pids = [(f.category, f.key, f.value) for f in facts]
    assert ("food", "taste_pref", ["辣"]) in pids


def test_extract_taste_pref_sweet():
    facts = extract_facts("我喜欢甜")
    assert any(f.key == "taste_pref" and "甜" in f.value for f in facts)


def test_extract_drinks():
    facts = extract_facts("我喜欢喝红牛")
    assert any(f.key == "favorite_drinks" and "红牛" in f.value for f in facts)


def test_extract_snacks_multi():
    facts = extract_facts("我喜欢吃薯片和辣条")
    drink_or_snack = [f for f in facts if f.key in ("favorite_snacks", "favorite_drinks")]
    assert drink_or_snack, "应抽到 snacks/drinks"
    values = drink_or_snack[0].value
    assert "薯片" in values and "辣条" in values


def test_extract_dislike():
    facts = extract_facts("我不喜欢吃花生")
    assert any(f.key == "dislike_foods" and "花生" in f.value for f in facts)


def test_extract_preferred_time():
    facts = extract_facts("我喜欢通宵")
    assert any(f.key == "preferred_time" and f.value == "overnight" for f in facts)


def test_extract_main_game():
    facts = extract_facts("我玩 LOL")
    assert any(f.key == "main_game" and f.value == "LOL" for f in facts)


def test_extract_preferred_seat():
    facts = extract_facts("喜欢坐 D8")
    assert any(f.key == "preferred_seat" and f.value == "D8" for f in facts)


def test_extract_returns_empty_for_unmatched():
    """无法 regex 命中 → 空 list；上层应走 LLM fallback（Commit 3）或反问用户"""
    assert extract_facts("我家有猫") == []


# ── parse_reverse_training 端到端 ──────────────────────

def test_parse_full_path():
    triggered, facts = parse_reverse_training("记住我喜欢辣")
    assert triggered is True
    assert len(facts) >= 1
    assert facts[0].source == "explicit_user"
    assert facts[0].confidence == 1.0


def test_parse_no_trigger_returns_empty():
    triggered, facts = parse_reverse_training("你好今天天气真好")
    assert triggered is False
    assert facts == []


def test_parse_trigger_but_no_facts():
    """触发词命中但 content 不可 regex 抽取 → triggered=True, facts=[]
    上层 dispatcher 应反问用户"""
    triggered, facts = parse_reverse_training("记住我家有只很可爱的猫")
    assert triggered is True
    assert facts == []
