from datetime import datetime, timezone

import pytest

from apps.bot8p.alerts import snapshot
from apps.bot8p.alerts.snapshot import UpstreamError, load_snapshot

NOW = datetime(2026, 5, 22, 10, 30, tzinfo=timezone.utc)


async def test_load_snapshot_happy_path_mock():
    # 默认 BOT8P_U1_MODE=mock：走真实 mock client + fixture。
    snap = await load_snapshot("S1", "site-1", {"device_offline"}, True, NOW)
    assert snap["store_id"] == "S1"
    assert snap["in_business_hours"] is True
    assert isinstance(snap["devices"], list)
    assert len(snap["devices"]) > 0


async def test_load_snapshot_skips_device_fetch_when_type_disabled():
    snap = await load_snapshot("S1", "site-1", set(), True, NOW)
    assert "devices" not in snap


async def test_missing_devices_key_raises(monkeypatch):
    async def _broken(site_id):
        return {"site_id": site_id}  # 无 devices 键

    monkeypatch.setattr(snapshot.device_client, "get_devices_realtime", _broken)
    with pytest.raises(UpstreamError):
        await load_snapshot("S1", "site-1", {"device_offline"}, True, NOW)


async def test_device_missing_required_field_raises(monkeypatch):
    async def _broken(site_id):
        return {"site_id": site_id, "devices": [{"device_id": "PC1"}]}  # 缺 status

    monkeypatch.setattr(snapshot.device_client, "get_devices_realtime", _broken)
    with pytest.raises(UpstreamError):
        await load_snapshot("S1", "site-1", {"device_offline"}, True, NOW)


async def test_upstream_exception_wrapped(monkeypatch):
    async def _boom(site_id):
        raise RuntimeError("5xx")

    monkeypatch.setattr(snapshot.device_client, "get_devices_realtime", _boom)
    with pytest.raises(UpstreamError):
        await load_snapshot("S1", "site-1", {"device_offline"}, True, NOW)
