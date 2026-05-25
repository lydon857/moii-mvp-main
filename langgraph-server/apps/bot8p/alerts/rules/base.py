from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, runtime_checkable


class RuleError(Exception):
    """单规则 evaluate 内部 BUG —— engine 捕获后 skip 此规则，其他规则继续。"""


@dataclass(frozen=True)
class AlertCandidate:
    rule_type: str
    dedup_key: str
    severity: str
    title: str
    body_template: str
    body_params: dict[str, Any]
    deeplink: str
    snapshot: dict[str, Any]  # 触发时刻快照值（落地页防撕裂）


@dataclass(frozen=True)
class AlertEvent:
    """持久化行的内存映射：candidate + 持久化期才赋的字段。
    store_mod.assign_alert_id(cand, now) -> AlertEvent 在 persist 前把 candidate 扩展成 AlertEvent；
    push.send / _audit_alert_push 一律读 AlertEvent。"""

    # —— 来自 candidate（拷贝） ——
    rule_type: str
    dedup_key: str
    severity: str
    title: str
    body_template: str
    body_params: dict[str, Any]
    deeplink: str
    snapshot: dict[str, Any]
    store_id: str
    # —— persist 期赋值 ——
    alert_id: str  # alt_{YYYYMMDD}_{seq}
    triggered_at: Any  # datetime，= 触发 tick 的 now
    # —— push/update 后回填（默认空，update_status 写回新副本） ——
    push_id: str | None = None
    channels_succeeded: list[str] | None = None
    last_error: str | None = None


@runtime_checkable
class Rule(Protocol):
    type: str

    def evaluate(
        self, snapshot: dict[str, Any], thresholds: dict[str, Any], now: datetime
    ) -> list[AlertCandidate]:
        """纯函数：输入快照→输出候选，不碰时间/IO/DB（S4 可单测）。"""
        ...
