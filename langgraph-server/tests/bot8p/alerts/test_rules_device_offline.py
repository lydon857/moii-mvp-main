from datetime import datetime, timezone, timedelta

from apps.bot8p.alerts.rules.device_offline import DeviceOfflineRule

NOW = datetime(2026, 5, 22, 10, 30, tzinfo=timezone.utc)
TH = {"offline_minutes": 120}


def _dev(device_id, status="online", heartbeat=NOW):
    return {"device_id": device_id, "device_no": f"{device_id}号机", "category": "PC",
            "last_heartbeat_at": heartbeat, "status": status}


def test_offline_device_fires():
    snap = {"devices": [_dev("PC017", "online", NOW - timedelta(minutes=130))],
            "in_business_hours": True, "store_id": "S1"}
    out = DeviceOfflineRule().evaluate(snap, TH, NOW)
    assert len(out) == 1
    assert out[0].rule_type == "device_offline"
    assert "PC017" in out[0].dedup_key
    assert out[0].dedup_key.endswith("2026-05-22-10")  # 小时桶


def test_recent_heartbeat_does_not_fire():
    snap = {"devices": [_dev("PC017", "online", NOW - timedelta(minutes=10))],
            "in_business_hours": True, "store_id": "S1"}
    assert DeviceOfflineRule().evaluate(snap, TH, NOW) == []


def test_maintenance_and_null_heartbeat_skipped():
    snap = {"devices": [_dev("M1", "maintenance", NOW - timedelta(hours=5)),
                        _dev("N1", "online", None)],
            "in_business_hours": True, "store_id": "S1"}
    assert DeviceOfflineRule().evaluate(snap, TH, NOW) == []


def test_threshold_override_from_u3():
    snap = {"devices": [_dev("PC017", "online", NOW - timedelta(minutes=40))],
            "in_business_hours": True, "store_id": "S1"}
    assert DeviceOfflineRule().evaluate(snap, {"offline_minutes": 30}, NOW)  # 30min 阈值 → 触发
