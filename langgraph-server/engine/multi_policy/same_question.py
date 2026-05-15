"""same_question hash — 同问识别（用于策略缓存键）。

去停用词 + Trim + 小写 + MD5 → 16 位 hex。
"""

from __future__ import annotations

import hashlib
import re


_STOPWORDS = frozenset([
    "的", "了", "啊", "呢", "吗", "吧", "呀", "哦", "嗯", "哈",
    "请问", "麻烦", "一下", "帮我", "可以", "能不能", "好不好",
    "the", "a", "an", "is", "are", "do", "does", "please",
])

_NORMALIZE_RE = re.compile(r"[\s　\.,，。！？!?、:：;；]+")


def normalize(text: str) -> str:
    """同问归一：去标点空白 → 删停用词 → 小写。"""
    if not text:
        return ""
    cleaned = _NORMALIZE_RE.sub("", text).lower()
    if not cleaned:
        return ""
    for stop in _STOPWORDS:
        cleaned = cleaned.replace(stop, "")
    return cleaned.strip()


def hash_question(text: str) -> str:
    """返回 16 位 hex；空文本返回空串便于上游短路。"""
    n = normalize(text)
    if not n:
        return ""
    return hashlib.md5(n.encode("utf-8")).hexdigest()[:16]


def is_same_question(a: str, b: str) -> bool:
    """同问比较：归一后字面相等即同问。"""
    return bool(hash_question(a)) and hash_question(a) == hash_question(b)
