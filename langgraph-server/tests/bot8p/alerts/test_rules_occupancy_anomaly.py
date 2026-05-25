from datetime import datetime, timezone

from apps.bot8p.alerts.rules.occupancy_anomaly import OccupancyAnomalyRule

NOW = datetime(2026, 5, 22, 15, 30, tzinfo=timezone.utc)
TH = {"drop_pp": 11, "occupancy_floor": 10}


def _snap(this_occ, lastweek_occ, machine_count=120, hour=15):
    return {"store_id": "S1", "in_business_hours": True, "current_hour": hour,
            "hourly": [
                {"date": "2026-05-22", "hour": hour, "revenue_cents": 1, "occupancy_rate": this_occ,
                 "machine_count": machine_count, "is_complete": True},
                {"date": "2026-05-15", "hour": hour, "revenue_cents": 1, "occupancy_rate": lastweek_occ,
                 "machine_count": machine_count, "is_complete": True},
            ]}


def test_occupancy_drop_fires():
    # 上周 0.71，本周 0.55 → 掉 16pp > 11pp，machine_count 120 ≥ 10
    out = OccupancyAnomalyRule().evaluate(_snap(0.55, 0.71), TH, NOW)
    assert len(out) == 1 and out[0].rule_type == "occupancy_anomaly"


def test_no_fire_when_drop_below_pp():
    out = OccupancyAnomalyRule().evaluate(_snap(0.65, 0.71), TH, NOW)  # 掉 6pp < 11pp
    assert out == []


def test_skip_when_machine_count_below_floor():
    out = OccupancyAnomalyRule().evaluate(_snap(0.40, 0.71, machine_count=8), TH, NOW)
    assert out == []   # 机房太小（8<10）不报


def test_uses_drop_pp_not_zscore():
    # 回归冲突注（#9 强化）：口径是 drop_pp（百分点），不是 occupancy_zscore=2.0。
    # (1) 阈值字典无任何 zscore 键；(2) 触发文案讲「百分点」而非标准差。
    rule = OccupancyAnomalyRule()
    assert all("zscore" not in k.lower() for k in TH)            # 阈值无 zscore 键
    out = rule.evaluate(_snap(0.55, 0.71), TH, NOW)
    assert len(out) == 1
    assert "百分点" in out[0].title and "百分点" in out[0].body_template
    assert "标准差" not in out[0].body_template and "zscore" not in out[0].body_template.lower()
    # 给一个本应「z-score 会报但 drop_pp 不报」的样本：掉 6pp（<11pp）必不触发
    assert OccupancyAnomalyRule().evaluate(_snap(0.65, 0.71), TH, NOW) == []
