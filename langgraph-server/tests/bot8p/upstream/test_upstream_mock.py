from datetime import datetime

from apps.bot8p.upstream.auth_client import exchange_store_tokens
from apps.bot8p.upstream.device_client import get_devices_realtime
from apps.bot8p.upstream.kpi_hourly_client import get_kpi_hourly
from apps.bot8p.upstream.threshold_client import get_thresholds


async def test_u1_mock_returns_parsed_devices():
    resp = await get_devices_realtime("site-42")
    assert resp["site_id"] == "site-42"  # site_id echoed
    assert isinstance(resp["devices"], list)
    assert len(resp["devices"]) == 120
    # last_heartbeat_at parsed into datetime objects (or None)
    for d in resp["devices"]:
        hb = d["last_heartbeat_at"]
        assert hb is None or isinstance(hb, datetime)


async def test_u1_mock_offline_devices_present():
    # 离线机 100% 触发的前提：fixture 中存在远古心跳（F1/F8）。
    resp = await get_devices_realtime("site-1")
    old = [d for d in resp["devices"]
           if d["last_heartbeat_at"] is not None and d["last_heartbeat_at"].year == 2020]
    assert len(old) > 0


async def test_u9_mock_one_token_per_store():
    resp = await exchange_store_tokens("svc-tok", ["S1", "S2", "S3"], ["read"])
    assert len(resp["tokens"]) == 3
    assert resp["failures"] == []
    site_ids = {t["site_id"] for t in resp["tokens"]}
    assert site_ids == {"S1", "S2", "S3"}
    for t in resp["tokens"]:
        assert t["scope"] == ["read"]


async def test_u2h_mock_returns_hourly_rows():
    resp = await get_kpi_hourly("site-7")
    assert resp["site_id"] == "site-7"  # site_id echoed
    assert isinstance(resp["hourly"], list) and len(resp["hourly"]) > 0
    for row in resp["hourly"]:
        # U2-h 行契约：规则消费的字段齐备
        for key in ("date", "hour", "revenue_cents", "occupancy_rate", "machine_count", "is_complete"):
            assert key in row


async def test_u3_mock_returns_three_rules_with_drop_pp_not_zscore():
    resp = await get_thresholds("site-9")
    assert resp["site_id"] == "site-9"  # site_id echoed
    types = {t["rule_type"] for t in resp["thresholds"]}
    assert types == {"device_offline", "revenue_drop", "occupancy_anomaly"}
    occ = next(t for t in resp["thresholds"] if t["rule_type"] == "occupancy_anomaly")
    assert "drop_pp" in occ and not any("zscore" in k.lower() for k in occ)  # 口径回归

