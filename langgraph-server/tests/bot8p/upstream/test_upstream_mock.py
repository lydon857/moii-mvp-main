from datetime import datetime

from apps.bot8p.upstream.auth_client import exchange_store_tokens
from apps.bot8p.upstream.device_client import get_devices_realtime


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
