"""Fault 路由器 — 把用户原始话术匹配到具体 fault_id

C2 (#91)：dispatcher 检测到 intent=fault + 有 machine_no 时，
调用 match_fault(query) 拿到 fault_id，再启动 guidance FSM。

匹配策略（v1，简单且可解释）：
- 启动时扫一遍 yamls/ 目录，把所有 triggers 关键词读进内存
- match 时按"关键词最长优先"扫一遍 query，第一个命中即返回
- 找不到 → None（dispatcher 走原 fault skill 兜底）

故意不引入 LLM / embedding：guidance YAML 是有限集（4-20 个 fault），
关键词命中已经够用，加 LLM 反而引入不可控延迟。
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

import yaml

from engine.fault_yaml_loader import fault_dir

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _build_trigger_index() -> list[tuple[str, str]]:
    """扫 yamls/ 目录，返回 [(keyword, fault_id), ...]，按 keyword 长度倒序。

    长度倒序的目的：避免 "网" 抢先于 "上不了网" 命中。
    """
    base = fault_dir()
    if not base.exists():
        logger.warning("fault yamls 目录不存在: %s", base)
        return []

    index: list[tuple[str, str]] = []
    for path in sorted(base.glob("*.yaml")):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except (OSError, yaml.YAMLError) as e:
            logger.warning("加载 fault YAML 失败 %s: %s", path, e)
            continue

        fault_id = data.get("id")
        triggers = data.get("triggers") or []
        if not fault_id or not isinstance(triggers, list):
            continue
        for kw in triggers:
            if isinstance(kw, str) and kw.strip():
                index.append((kw.strip(), fault_id))

    index.sort(key=lambda x: len(x[0]), reverse=True)
    logger.info("fault trigger index 加载完成：%d 条", len(index))
    return index


def match_fault(query: str) -> str | None:
    """把 query 匹配到 fault_id；找不到返回 None。

    - 不区分大小写（中文无影响，主要给英文关键词留余地）
    - 子串匹配，不做分词（中文分词成本高且 trigger 本身就是短语）
    """
    if not query:
        return None
    q = query.lower()
    for kw, fault_id in _build_trigger_index():
        if kw.lower() in q:
            return fault_id
    return None


def reset_cache() -> None:
    """测试 / 热重载用"""
    _build_trigger_index.cache_clear()
