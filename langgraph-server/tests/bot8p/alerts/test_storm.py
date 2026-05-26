"""Step 44：风暴聚合纯函数（无 DB / 无 IO）。

aggregate_if_storm：单店单 tick 候选数 > storm_threshold（默认 3）→ 聚合成 1 条
storm_aggregated；或当小时已发 sent_this_hour >= hourly_soft_cap（默认 10）→ 也只发 1 条。
否则原样返回 pending。
"""
from __future__ import annotations

from apps.bot8p.alerts.rules.base import AlertCandidate
from apps.bot8p.alerts.storm import aggregate_if_storm


def _cand(rule_type: str, suffix: str, severity: str = "warning") -> AlertCandidate:
    return AlertCandidate(
        rule_type=rule_type,
        dedup_key=f"S1:{rule_type}:2026052510:{suffix}",
        severity=severity,
        title=f"{rule_type} {suffix}",
        body_template="{n} 异常",
        body_params={"n": suffix},
        deeplink="/d",
        snapshot={"site_id": "S1"},
    )


def test_over_threshold_aggregates_to_one():
    pending = [_cand("device_offline", str(i)) for i in range(4)]  # 4 > 3
    out = aggregate_if_storm(pending, "S1")
    assert len(out) == 1
    assert out[0].rule_type == "storm_aggregated"


def test_at_threshold_returns_unchanged():
    pending = [_cand("device_offline", str(i)) for i in range(3)]  # 3 == threshold
    out = aggregate_if_storm(pending, "S1", sent_this_hour=0)
    assert out == pending
    assert all(c.rule_type == "device_offline" for c in out)


def test_soft_cap_aggregates_even_below_threshold():
    pending = [_cand("revenue_drop", "0"), _cand("occupancy_anomaly", "1")]  # 2 <= 3
    out = aggregate_if_storm(pending, "S1", sent_this_hour=10)  # >= hourly_soft_cap
    assert len(out) == 1
    assert out[0].rule_type == "storm_aggregated"


def test_aggregated_snapshot_carries_count_and_rule_types():
    pending = [
        _cand("device_offline", "0"),
        _cand("device_offline", "1"),
        _cand("revenue_drop", "2"),
        _cand("occupancy_anomaly", "3"),
    ]
    out = aggregate_if_storm(pending, "S1")
    agg = out[0]
    assert agg.snapshot["aggregated_count"] == 4
    assert set(agg.snapshot["rule_types"]) == {
        "device_offline", "revenue_drop", "occupancy_anomaly"
    }
    assert len(agg.snapshot["child_dedup_keys"]) == 4


def test_severity_is_highest_among_children():
    pending = [
        _cand("device_offline", "0", severity="warning"),
        _cand("revenue_drop", "1", severity="critical"),
        _cand("occupancy_anomaly", "2", severity="info"),
    ]
    # 5 children needed to cross threshold; pad with warnings
    pending += [_cand("device_offline", "3"), _cand("device_offline", "4")]
    out = aggregate_if_storm(pending, "S1")
    assert out[0].severity == "critical"


def test_empty_pending_returns_empty():
    assert aggregate_if_storm([], "S1") == []
