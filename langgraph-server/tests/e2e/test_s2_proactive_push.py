"""S2 主动推送 — CareRulesEngine 加载**真实出货 care 规则**(knowledge-base/care_rules/example.yaml)
并验证触发(MOII-321 Q2)。

注：CareRulesEngine 目前还没接进任何 chat/HTTP 活路径（action_flow.py 标 Phase 2 / 6月 wiring），
所以"主动推送"无法做 HTTP e2e；本套在"真实规则 YAML → loader → CareRulesEngine.match"这条
真实配置链路上验证：真实 lunch_push(时段)/balance_low(状态)能正确解析并触发，idle 时不误触发。
（食物反幻觉护栏的真实 chat e2e 见 test_food_hallucination_guard.py。）
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from engine.care_rules import CareRulesEngine
from engine.care_rules_loader import parse_rules_yaml

pytestmark = pytest.mark.asyncio

# 真实出货 care 规则配置（与 prod 多店 <site_id>.yaml 同 schema）
_REAL_RULES_YAML = (
    Path(__file__).resolve().parents[3] / "knowledge-base" / "care_rules" / "example.yaml"
)


def _engine() -> CareRulesEngine:
    return CareRulesEngine.from_rules(parse_rules_yaml(_REAL_RULES_YAML.read_text(encoding="utf-8")))


def _ts_at_hour(hour: int) -> float:
    lt = time.localtime()
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hour, 30, 0, 0, 0, -1))


async def test_s2_real_rules_lunch_push_fires_at_mealtime():
    """真实规则:12:30 饭点 + 余额充足 → lunch_push(time_window)主动触发,intent=food。"""
    eng = _engine()
    ts = _ts_at_hour(12)
    hit = eng.match({"user_memory": {"balance": 100}, "__time_override": ts}, now=ts)
    assert hit is not None, "饭点应触发主动推送"
    assert hit.name == "lunch_push", f"应触发 lunch_push，实际 {hit.name}"
    assert hit.intent_override == "food"


async def test_s2_real_rules_balance_low_takes_priority():
    """真实规则:余额<10(state)优先级(7)高于时段(4)→ 即便饭点也先推 balance_low。"""
    eng = _engine()
    ts = _ts_at_hour(12)
    hit = eng.match({"user_memory": {"balance": 5}, "__time_override": ts}, now=ts)
    assert hit is not None and hit.name == "balance_low_push", f"低余额应优先,实际 {hit and hit.name}"
    assert hit.intent_override == "billing"


async def test_s2_real_rules_no_push_when_idle():
    """非饭点 + 余额充足 + 无行为/累计 → 不误触发。"""
    eng = _engine()
    ts = _ts_at_hour(3)
    hit = eng.match({"user_memory": {"balance": 100}, "__time_override": ts}, now=ts)
    assert hit is None, f"idle 不该触发，却推了 {hit and hit.name}"
