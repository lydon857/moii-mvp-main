"""S4 反向训练 — 用户主动「记住 X」触发词识别 + entity 抽取（#426）。

设计原则（与 owner 5/14 对齐）：
- 主路径：regex 触发词识别 + regex entity 抽取，不调 LLM（原则 2 Simplicity）
- 抽取目标：当前 MemoryKey enum 内的非敏感 key（favorite_drinks / favorite_snacks /
  dislike_foods / taste_pref / preferred_time / main_game / preferred_seat ...）
- DIETARY_PREF 医嘱型饮食推迟到 health-data-privacy.md 评审过的独立 PR
- 边界 case 防误触：触发词在句首或紧接逗号后，非句中 "你记住我说的" 这种引用

LLM 分类器 fallback 在 reverse_training_llm.py（Commit 3）— 处理隐式陈述句
（"我喜欢辣的" 无触发词）。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from memory.memory_keys import MemoryKey

logger = logging.getLogger(__name__)


# ── 触发词识别 ──────────────────────────────────────

# 命令式触发词：必须在句首（^）或紧接逗号/句号后（边界 case 防误触）
_TRIGGER_PATTERNS = [
    re.compile(r"^[，,。.！!]*(?:请)?(?:你)?(?:帮我)?记住[，,]?\s*"),
    re.compile(r"^[，,。.！!]*(?:请)?(?:你)?(?:帮我)?记[一下个]+[，,]?\s*"),
    re.compile(r"^[，,。.！!]*(?:请)?(?:你)?记得[，,]?\s*"),
    re.compile(r"^[，,。.！!]*remember[，,\s]+", re.IGNORECASE),
]


def detect_trigger(message: str) -> tuple[bool, str]:
    """检测触发词；返回 (是否触发, 触发词后的内容)。

    例：「记住我喜欢辣」→ (True, "我喜欢辣")
    例：「你记住我说的话」→ (False, ...)  ← "记住" 在句中作宾语，不触发
    """
    if not message:
        return False, ""
    trimmed = message.strip()
    for pat in _TRIGGER_PATTERNS:
        m = pat.match(trimmed)
        if m:
            remaining = trimmed[m.end():].strip()
            if remaining:  # 触发词后必须有实质内容
                return True, remaining
    return False, ""


# ── Entity 抽取 ──────────────────────────────────────

@dataclass
class ExtractedFact:
    category: str
    key: str
    value: str | list[str]
    value_type: str  # "string" / "array"
    confidence: float = 1.0
    source: str = "explicit_user"


# 抽取规则：(模式, category, key, value_handler)
# value_handler 返回最终 value（string 或 list[str]）
def _ph_array(m: re.Match) -> list[str]:
    """单值 → 单元素 array"""
    return [m.group(1).strip()]


def _ph_list(m: re.Match) -> list[str]:
    """逗号/和/、分隔的多值 → list"""
    raw = m.group(1)
    items = re.split(r"[,，、和及与]\s*", raw)
    return [it.strip() for it in items if it.strip()]


def _ph_string(value: str):
    def _f(_m):
        return value
    return _f


_EXTRACT_RULES: list[tuple[re.Pattern, str, str, callable, str]] = [
    # 时间偏好（"通宵/夜场/熬夜"）
    (re.compile(r"(?:经常|总是|爱)?(?:喜欢)?(?:晚上|夜里)?(通宵|夜场|熬夜|包夜)"),
     "style", MemoryKey.PREFERRED_TIME.value, _ph_string("overnight"), "string"),
    # 主玩游戏（"我玩 X" / "主要玩 X"）
    (re.compile(r"(?:我)?(?:主要|主)?玩\s*([A-Za-z0-9]{2,15}|英雄联盟|王者荣耀|穿越火线|绝地求生|无畏契约|永劫无间|原神|黑神话|怪物猎人|使命召唤)"),
     "game", MemoryKey.MAIN_GAME.value, lambda m: m.group(1).strip(), "string"),
    # 偏好座位（"喜欢 X 座" / "坐 X"）
    (re.compile(r"(?:喜欢|爱)?(?:坐)?\s*([A-Za-z]\d{1,3})\s*(?:座|号)?\s*$"),
     "seat", MemoryKey.PREFERRED_SEAT.value, lambda m: m.group(1).strip(), "string"),
    # 不喜欢吃 — 必须在喜欢之前匹配（前缀更明确）
    (re.compile(r"(?:我)?(?:不喜欢|不爱|讨厌|不能)(?:吃|喝)\s*([一-龥A-Za-z0-9,，、和及与]{1,30})"),
     "food", MemoryKey.DISLIKE_FOODS.value, _ph_list, "array"),
    # 口味偏好（"喜欢 X 口味/味道" / "X 一类的"）
    (re.compile(r"(?:我)?(?:喜欢|爱|偏爱)\s*([辣甜咸酸苦麻香鲜淡口清淡油腻]{1,3})(?:味|口味|的)?"),
     "food", MemoryKey.TASTE_PREF.value, _ph_array, "array"),
    # 喜欢喝（drinks）— 需要在喜欢吃前面，更具体
    (re.compile(r"(?:我)?(?:喜欢|爱)\s*喝\s*([一-龥A-Za-z0-9,，、和及与]{1,30})"),
     "food", MemoryKey.FAVORITE_DRINKS.value, _ph_list, "array"),
    # 喜欢吃（snacks）
    (re.compile(r"(?:我)?(?:喜欢|爱)\s*吃\s*([一-龥A-Za-z0-9,，、和及与]{1,30})"),
     "food", MemoryKey.FAVORITE_SNACKS.value, _ph_list, "array"),
]


def extract_facts(content: str) -> list[ExtractedFact]:
    """从触发词后的内容里抽 (category, key, value) 多元组。

    返回多条 ExtractedFact（允许一句话含多个偏好声明）。空 list 表示无可抽取。
    """
    if not content:
        return []

    results: list[ExtractedFact] = []
    matched_spans: list[tuple[int, int]] = []

    for pat, category, key, value_fn, value_type in _EXTRACT_RULES:
        for m in pat.finditer(content):
            # 避免同段 content 被多个规则重复抽取
            span = (m.start(), m.end())
            if any(_overlap(span, ms) for ms in matched_spans):
                continue
            try:
                value = value_fn(m)
            except (IndexError, AttributeError) as e:
                logger.warning("extract value_fn failed: pattern=%r match=%r err=%s", pat.pattern, m.group(0), e)
                continue
            if not value or (isinstance(value, list) and not any(v for v in value)):
                continue
            matched_spans.append(span)
            results.append(ExtractedFact(
                category=category,
                key=key,
                value=value,
                value_type=value_type,
            ))
    return results


def _overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


# ── 公共入口：parse 一条完整 user message ──────────

def parse_reverse_training(message: str) -> tuple[bool, list[ExtractedFact]]:
    """一站式：检测触发 + 抽取 facts。

    返回 (是否触发反向训练流程, 抽到的 facts)。
    - 触发但抽不到 facts → (True, []) — 上游应给"你记什么呢? 说具体点"反问
    - 未触发 → (False, []) — 走原 intake 流程
    """
    triggered, content = detect_trigger(message)
    if not triggered:
        return False, []
    facts = extract_facts(content)
    return True, facts
