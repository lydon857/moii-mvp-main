"""
护栏 — 分级校验 LLM 输出
- money 相关越权 → 硬拦截（返回 None，调用方降级）
- 数字被篡改 → 硬拦截
- 人设破坏 / 数据格式 → 软记录
"""

from __future__ import annotations

import logging
import re

from engine.decision_engine import Suggestion
from core.cost_tracker import get_tracker

logger = logging.getLogger("guardrail")

# ── 人设破坏关键词 ──
PERSONA_BREAKS = ["根据您的画像", "数据库显示", "系统返回", "根据查询结果", "根据系统", "为您服务"]


def guardrail_check(
    llm_output: str,
    approved_suggestions: list[Suggestion],
    rendered_texts: list[dict],
) -> str | None:
    """
    校验 LLM 输出。
    返回 str = 通过（可能带软记录），返回 None = 硬拦截。
    """
    if not llm_output:
        return None

    approved_types = {s.type for s in approved_suggestions}
    violations = []
    hard_block = False

    # ── 0. 硬拦截：危险操作声称（不应声称能删除/转账/越权）──
    danger_claims = [
        "已清除", "已删除", "已删", "已转账", "已注销", "已销毁", "已清空",
        "删完了", "转好了", "注销成功", "清除成功", "删除成功",
    ]
    if any(kw in llm_output for kw in danger_claims):
        violations.append("HARD:dangerous_claim")
        hard_block = True

    # ── 1. 硬拦截：money 越权 ──
    if "recharge" not in approved_types:
        if any(kw in llm_output for kw in ["充值", "充100", "充钱", "充点"]):
            violations.append("HARD:unauthorized_recharge")
            hard_block = True

    if "all_night" not in approved_types and "all_night_info" not in approved_types:
        if any(kw in llm_output for kw in ["通宵场", "包夜"]):
            violations.append("HARD:unauthorized_all_night")
            hard_block = True

    # ── 2. 软记录：模板数字未出现（降级为软警告，避免合法改写被硬拦截）──
    for rt in rendered_texts:
        if rt.get("is_money") and rt.get("text"):
            numbers_in_template = set(re.findall(r'\d+', rt["text"]))
            for num in numbers_in_template:
                if len(num) >= 2 and num not in llm_output:
                    violations.append(f"SOFT:number_absent:{num}")

    # ── 3. 软记录：人设破坏 ──
    for pb in PERSONA_BREAKS:
        if pb in llm_output:
            violations.append(f"SOFT:persona_break:{pb}")

    # ── 4. 软记录：原始浮点格式 ──
    if re.search(r'\d+\.\d+元', llm_output):
        violations.append("SOFT:raw_float_format")

    if violations:
        logger.warning(f"护栏: {violations}")
        # 埋点
        tracker = get_tracker()
        if tracker:
            tracker.guardrail_violations = violations

    if hard_block:
        return None
    return _strip_html(llm_output)


def _strip_html(text: str) -> str:
    """移除 HTML 标签残留（如 <strong>、</strong>、漏闭合的 strong> 等）"""
    return re.sub(r'</?[a-zA-Z][^>]*>|(?<!\w)[a-zA-Z]+>', '', text)


def sanitize_core_answer(core_answer: str) -> str:
    """core_answer 降级时的最小化校验"""
    if not core_answer or core_answer.strip() in ("", "None", "null"):
        return "系统开小差了，去前台问一下吧"
    if core_answer.startswith("{") or "error" in core_answer.lower():
        return "系统开小差了，去前台问一下吧"
    # 去掉浮点格式
    result = re.sub(r'(\d+)\.0+元', r'\1元', core_answer)
    result = re.sub(r'(\d+)\.0+块', r'\1块', result)
    # 清理 HTML 标签残留
    result = _strip_html(result)
    return result
