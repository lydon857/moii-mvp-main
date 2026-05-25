from datetime import datetime, timezone

from apps.bot8p.alerts.rules.revenue_drop import RevenueDropRule

NOW = datetime(2026, 5, 22, 15, 30, tzinfo=timezone.utc)  # 15 点
TH = {"drop_ratio": 0.10, "revenue_floor": 200}


def _snap(this_rev_cents, lastweek_rev_cents, hour=15):
    # U2-h hourly：本小时 + 上周同小时（同 weekday 同 hour）
    return {"store_id": "S1", "in_business_hours": True, "current_hour": hour,
            "hourly": [
                {"date": "2026-05-22", "hour": hour, "revenue_cents": this_rev_cents,
                 "occupancy_rate": 0.7, "machine_count": 120, "is_complete": True},
                {"date": "2026-05-15", "hour": hour, "revenue_cents": lastweek_rev_cents,
                 "occupancy_rate": 0.7, "machine_count": 120, "is_complete": True},
            ]}


def test_revenue_drop_fires():
    # 上周 100000 分(=1000元≥地板200)，本周 80000 分 → 跌 20% > 10%
    out = RevenueDropRule().evaluate(_snap(80000, 100000), TH, NOW)
    assert len(out) == 1 and out[0].rule_type == "revenue_drop"
    assert out[0].dedup_key == "S1:revenue_drop:2026-05-22-15"


def test_no_fire_when_drop_below_ratio():
    out = RevenueDropRule().evaluate(_snap(95000, 100000), TH, NOW)  # 跌 5% < 10%
    assert out == []


def test_skip_when_baseline_below_floor():
    # 上周 15000 分 = 150 元 < revenue_floor 200 元(=20000 分) → 跳过（小基数防误报）
    out = RevenueDropRule().evaluate(_snap(5000, 15000), TH, NOW)
    assert out == []


def test_skip_when_no_lastweek_baseline():
    snap = {"store_id": "S1", "in_business_hours": True, "current_hour": 15,
            "hourly": [{"date": "2026-05-22", "hour": 15, "revenue_cents": 80000,
                        "occupancy_rate": 0.7, "machine_count": 120, "is_complete": True}]}
    assert RevenueDropRule().evaluate(snap, TH, NOW) == []


def test_skip_when_current_hour_incomplete():
    snap = _snap(80000, 100000)
    snap["hourly"][0]["is_complete"] = False    # 本小时未过完
    assert RevenueDropRule().evaluate(snap, TH, NOW) == []
