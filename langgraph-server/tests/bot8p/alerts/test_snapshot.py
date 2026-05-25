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


# ── U2-h（revenue_drop / occupancy_anomaly）装配（M2-T2）─────────────


async def test_load_snapshot_u2h_happy_path_mock():
    snap = await load_snapshot("S1", "site-1", {"revenue_drop"}, True, NOW)
    assert isinstance(snap["hourly"], list) and len(snap["hourly"]) > 0
    assert snap["current_hour"] == NOW.hour  # 规则消费 current_hour


async def test_load_snapshot_sets_current_hour_even_for_device_only():
    # current_hour 总是填充（规则纯函数依赖它），与启用的规则集无关。
    snap = await load_snapshot("S1", "site-1", {"device_offline"}, True, NOW)
    assert snap["current_hour"] == NOW.hour


async def test_load_snapshot_skips_kpi_fetch_when_types_disabled():
    snap = await load_snapshot("S1", "site-1", {"device_offline"}, True, NOW)
    assert "hourly" not in snap


async def test_u2h_fetched_once_for_both_kpi_rules(monkeypatch):
    # revenue_drop + occupancy_anomaly 共享同一份 U2-h 快照，禁重复拉取。
    calls = []

    async def _spy(site_id, date_range="7d"):
        calls.append(site_id)
        return {"site_id": site_id, "hourly": [
            {"date": "2026-05-22", "hour": 10, "revenue_cents": 1, "occupancy_rate": 0.5,
             "machine_count": 120, "is_complete": True}]}

    monkeypatch.setattr(snapshot.kpi_hourly_client, "get_kpi_hourly", _spy)
    await load_snapshot("S1", "site-1", {"revenue_drop", "occupancy_anomaly"}, True, NOW)
    assert calls == ["site-1"]  # 仅一次


async def test_u2h_missing_required_field_raises(monkeypatch):
    async def _broken(site_id, date_range="7d"):
        return {"site_id": site_id, "hourly": [{"hour": 10}]}  # 缺 revenue_cents 等

    monkeypatch.setattr(snapshot.kpi_hourly_client, "get_kpi_hourly", _broken)
    with pytest.raises(UpstreamError):
        await load_snapshot("S1", "site-1", {"revenue_drop"}, True, NOW)


async def test_u2h_missing_date_raises(monkeypatch):
    # date 缺失须在 snapshot 边界拒（UpstreamError → skip 整店），而非漏到 _pick 的 KeyError。
    async def _broken(site_id, date_range="7d"):
        return {"site_id": site_id, "hourly": [
            {"hour": 10, "revenue_cents": 1, "occupancy_rate": 0.5, "machine_count": 120}]}

    monkeypatch.setattr(snapshot.kpi_hourly_client, "get_kpi_hourly", _broken)
    with pytest.raises(UpstreamError):
        await load_snapshot("S1", "site-1", {"revenue_drop"}, True, NOW)


async def test_u2h_missing_hourly_key_raises(monkeypatch):
    async def _broken(site_id, date_range="7d"):
        return {"site_id": site_id}  # 无 hourly 键

    monkeypatch.setattr(snapshot.kpi_hourly_client, "get_kpi_hourly", _broken)
    with pytest.raises(UpstreamError):
        await load_snapshot("S1", "site-1", {"occupancy_anomaly"}, True, NOW)


async def test_u2h_upstream_exception_wrapped(monkeypatch):
    async def _boom(site_id, date_range="7d"):
        raise RuntimeError("5xx")

    monkeypatch.setattr(snapshot.kpi_hourly_client, "get_kpi_hourly", _boom)
    with pytest.raises(UpstreamError):
        await load_snapshot("S1", "site-1", {"revenue_drop"}, True, NOW)
