"""告警风暴聚合（M2-T3 实装）。M2-T1 直通：原样返回候选，不聚合。"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from apps.bot8p.alerts.rules.base import AlertCandidate


def aggregate_if_storm(
    pending: list["AlertCandidate"], store_id: str
) -> list["AlertCandidate"]:
    """T1 直通；M2-T3 在此实现风暴检测与聚合。"""
    return pending
