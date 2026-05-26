"""告警风暴聚合（M2-T3 实装）。

单店单 tick 候选过多 → 聚合成 1 条 storm_aggregated，避免对运营轰炸。
纯函数：无 DB、无 IO，可单测（S4）。
"""
from __future__ import annotations

from apps.bot8p.alerts.rules.base import AlertCandidate

# 严重度排序：取 children 中最高者作为聚合候选的 severity。
_SEVERITY_ORDER = {"info": 0, "warning": 1, "critical": 2}

_STORM_RULE_TYPE = "storm_aggregated"
_DEFAULT_STORM_THRESHOLD = 3
_DEFAULT_HOURLY_SOFT_CAP = 10


def aggregate_if_storm(
    pending: list[AlertCandidate],
    store_id: str,
    storm_threshold: int = _DEFAULT_STORM_THRESHOLD,
    hourly_soft_cap: int = _DEFAULT_HOURLY_SOFT_CAP,
    sent_this_hour: int = 0,
) -> list[AlertCandidate]:
    """单店单 tick > storm_threshold → 聚合成 1 条 storm_aggregated 候选。

    软上限：当小时已发 sent_this_hour >= hourly_soft_cap → 也只发 1 条聚合。
    否则原样返回 pending。
    """
    if not pending:
        return pending
    over_threshold = len(pending) > storm_threshold
    over_soft_cap = sent_this_hour >= hourly_soft_cap
    if not over_threshold and not over_soft_cap:
        return pending
    return [_build_aggregate(pending, store_id)]


def _build_aggregate(pending: list[AlertCandidate], store_id: str) -> AlertCandidate:
    count = len(pending)
    rule_types = sorted({c.rule_type for c in pending})
    child_dedup_keys = [c.dedup_key for c in pending]
    severity = max(
        (c.severity for c in pending),
        key=lambda s: _SEVERITY_ORDER.get(s, 0),
        default="warning",
    )
    bucket = _hour_bucket(pending[0].dedup_key, store_id)
    return AlertCandidate(
        rule_type=_STORM_RULE_TYPE,
        dedup_key=f"{store_id}:{_STORM_RULE_TYPE}:{bucket}",
        severity=severity,
        title=f"{store_id} 触发 {count} 条告警",
        body_template="{store} 在本时段触发 {count} 条告警（{kinds}），已聚合提醒。",
        body_params={"store": store_id, "count": count, "kinds": "、".join(rule_types)},
        deeplink=f"/stores/{store_id}/alerts",
        snapshot={
            "aggregated_count": count,
            "rule_types": rule_types,
            "child_dedup_keys": child_dedup_keys,
        },
    )


def _hour_bucket(child_dedup_key: str, store_id: str) -> str:
    """复用子候选 dedup_key 的小时桶后缀（格式 {store}:{rule}:{bucket}:...）。

    取不到则回退 store_id，保证聚合候选 dedup_key 在同店同时段稳定可去重。
    """
    parts = child_dedup_key.split(":")
    return parts[2] if len(parts) >= 3 else store_id
