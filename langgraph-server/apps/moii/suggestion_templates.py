"""
建议模板层 — 策略文案渲染
从 templates.yml 加载（运营可编辑），支持热重载。
money 类模板直出不经 LLM，其他类给 LLM 润色。
所有模板必须有 valid_until（"permanent" 或 日期字符串）。
"""

from __future__ import annotations

import logging
import os
from datetime import date
from pathlib import Path

import yaml

from engine.decision_engine import Suggestion

logger = logging.getLogger("templates")


def _load_templates() -> dict[str, dict]:
    """从 templates.yml 加载模板"""
    yml_path = Path(__file__).parent / "templates.yml"
    if yml_path.exists():
        with open(yml_path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        logger.info(f"从 {yml_path} 加载了 {len(raw)} 个模板")
        return raw
    logger.warning(f"模板文件不存在: {yml_path}，使用空模板")
    return {}


SUGGESTION_TEMPLATES: dict[str, dict] = _load_templates()


# ── 动态模板回退：未命中时尝试通用模板 ──
def _get_generic_template(suggestion_id: str) -> dict | None:
    """对 continue_{game} / pair_{drink} / fav_{drink} 生成通用模板"""
    if suggestion_id.startswith("continue_"):
        game = suggestion_id[9:]
        return {"soft": f"上次玩{game}来着，今天继续？", "valid_until": "permanent", "is_money": False}
    if suggestion_id.startswith("pair_"):
        drink = suggestion_id[5:]
        return {"soft": f"来杯{drink}？", "valid_until": "permanent", "is_money": False}
    if suggestion_id.startswith("fav_"):
        item = suggestion_id[4:]
        return {"soft": f"老样子来个{item}？", "valid_until": "permanent", "is_money": False}
    return None


# ── 渲染函数 ──────────────────────────────────────────

def render_suggestion(suggestion: Suggestion) -> dict | None:
    """
    渲染 suggestion 的文案。
    返回 {"text": str, "is_money": bool, "level": str} 或 None（跳过）。
    """
    template = SUGGESTION_TEMPLATES.get(suggestion.id)

    # 模板未命中 → 尝试通用模板，仍未命中才告警
    if not template:
        template = _get_generic_template(suggestion.id)
        if not template:
            logger.warning(f"模板未命中: {suggestion.id}")
            return None

    # 过期检查（valid_until 强制非空）
    valid_until = template.get("valid_until")
    if valid_until is None:
        logger.error(f"模板缺少 valid_until: {suggestion.id}，拒绝加载")
        return None
    if valid_until != "permanent":
        try:
            if date.today() > date.fromisoformat(valid_until):
                logger.warning(f"模板已过期: {suggestion.id} valid_until={valid_until}")
                return None
        except ValueError:
            logger.error(f"模板 valid_until 格式错误: {suggestion.id} value={valid_until}")
            return None

    # 取文案
    text = template.get(suggestion.level)
    if not text and suggestion.level == "strong":
        text = template.get("soft")  # strong 没有就降级 soft

    if not text:
        return None

    return {
        "text": text,
        "is_money": template.get("is_money", False),
        "level": suggestion.level,
    }


def render_suggestions(suggestions: list[Suggestion]) -> list[dict]:
    """批量渲染，过滤掉 None"""
    result = []
    for s in suggestions:
        rendered = render_suggestion(s)
        if rendered:
            s.rendered_text = rendered["text"]
            s.is_money = rendered["is_money"]
            result.append(rendered)
    return result
