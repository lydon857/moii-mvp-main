"""S4 反向训练 — LLM 隐式陈述句分类器（regex miss 兜底）。

场景：用户说 "我喜欢辣的" / "我超爱通宵" / "我最近不太想吃辣" — 没明确触发词，
regex 也覆盖不全；LLM 判断是否表达 lasting preference + 抽出 (category, key, value)。

性能控制（避免每次 intake 都白调 LLM）：
- fast_path_skip: 短消息 / 纯问句 / 含明显非偏好关键词 → 跳过 LLM
- confidence < CONFIDENCE_THRESHOLD → 视为"无表达"，不写 facts
"""

from __future__ import annotations

import json
import logging
import re

from core.llm import get_llm
from engine.reverse_training import ExtractedFact

logger = logging.getLogger(__name__)


# 写入阈值：低置信度的"看起来像偏好"不写，避免污染 memory_facts
CONFIDENCE_THRESHOLD = 0.85

# 合法 (category, key) — 跟 reverse_training.py 主路径保持一致
_VALID_KEYS: set[tuple[str, str]] = {
    ("food", "taste_pref"),
    ("food", "favorite_drinks"),
    ("food", "favorite_snacks"),
    ("food", "dislike_foods"),
    ("style", "preferred_time"),
    ("game", "main_game"),
    ("seat", "preferred_seat"),
}


# fast_path 跳过：避免对明显非偏好消息调 LLM
#
# Codex review #121 P2 (5/15)：旧 char class `[多少钱余额]` 是任意单字符命中，
# `我喜欢花生`因含"花"被误 skip → 隐式偏好走不到 LLM 抽取。改成 (?:词组|词组)
# 整词命中，避免 false-positive。
_SKIP_PATTERNS = [
    re.compile(r"^[?？]+$"),                                                       # 纯问号
    re.compile(r"(?:多少钱|余额|还剩|花了多少|网费|扣费|账单|流水|剩多少)"),       # billing 类
    re.compile(r"(?:蓝屏|死机|卡了|卡顿|黑屏|断网|没网|打不开|坏了|报障|很慢|卡死)"),  # fault 类
    re.compile(r"^(你好|嗨|hi|hello)", re.IGNORECASE),                              # greeting
    re.compile(r"[?？]$"),                                                          # 问句结尾
]


def _should_skip_llm(message: str) -> bool:
    """fast-path：明显非偏好场景 → 跳 LLM 直接返回 'no preference'"""
    if not message or len(message.strip()) < 4:
        return True
    for pat in _SKIP_PATTERNS:
        if pat.search(message):
            return True
    return False


_CLASSIFIER_PROMPT = """你判断用户消息是否在表达一个长期偏好（lasting preference）。
注意：不是临时需求、不是问题、不是抱怨；要是用户**陈述自己长期喜好/习惯/口味/经常做的事**。

合法 (category, key) — 抽到的 fact 必须在以下白名单内（其他维度一律不抽）：
- (food, taste_pref): 口味偏好，array of {辣/甜/咸/酸/苦/麻/清淡/油腻}
- (food, favorite_drinks): 喜欢的具体饮料名，array of string
- (food, favorite_snacks): 喜欢的具体零食/食物名，array of string
- (food, dislike_foods): 不喜欢的食物，array of string
- (style, preferred_time): "overnight"|"evening"|"afternoon" 之一
- (game, main_game): 主玩游戏名，string
- (seat, preferred_seat): 偏好座位号（如 D8），string

输出 JSON：
{
  "is_preference": true/false,
  "confidence": 0.0-1.0,
  "facts": [
    {"category": "...", "key": "...", "value": "..." or ["..."], "value_type": "string"|"array"}
  ]
}

confidence 仅在 is_preference=true 时给值；is_preference=false 时 confidence=0, facts=[]。
保守阈值：如果不是明确偏好声明（如"听说"/"也许"/"可能"），is_preference=false。"""


async def classify_implicit_preference(message: str) -> tuple[bool, list[ExtractedFact]]:
    """LLM 判断 + 抽取 facts。

    返回 (is_preference_above_threshold, facts)。
    - is_preference=False 或 confidence < threshold → (False, [])
    """
    if _should_skip_llm(message):
        return False, []

    try:
        llm = await get_llm(temperature=0.1, json_mode=True, prefer="ollama")
    except Exception as e:
        logger.warning("classify_implicit get_llm failed: %s", e)
        return False, []

    try:
        resp = await llm.ainvoke([
            {"role": "system", "content": _CLASSIFIER_PROMPT},
            {"role": "user", "content": message},
        ])
        result = json.loads(resp.content)
    except (json.JSONDecodeError, Exception) as e:
        logger.warning("classify_implicit parse failed: %s", e)
        return False, []

    if not result.get("is_preference"):
        return False, []
    if float(result.get("confidence", 0)) < CONFIDENCE_THRESHOLD:
        return False, []

    facts: list[ExtractedFact] = []
    for f in result.get("facts", []):
        cat = f.get("category", "")
        key = f.get("key", "")
        if (cat, key) not in _VALID_KEYS:
            logger.info("classify_implicit skip out-of-whitelist key: cat=%s key=%s", cat, key)
            continue
        value = f.get("value")
        value_type = f.get("value_type", "string")
        if value_type == "array" and not isinstance(value, list):
            value = [value] if value else []
        if not value:
            continue
        # [MOII-365 C] LLM 隐式判定属于"系统推测用户有此偏好"，不是用户主动说"记住"
        # source=inferred → memory_writer._upsert_fact 推 desired_confidence=0.5
        # 区别于 regex 触发词命中的 explicit_user（用户主动 → confidence=1.0）
        facts.append(ExtractedFact(
            category=cat,
            key=key,
            value=value,
            value_type=value_type,
            confidence=0.5,
            source="inferred",
        ))
    return bool(facts), facts
