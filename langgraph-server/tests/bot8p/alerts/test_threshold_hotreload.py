"""threshold 热加载（U3 → 本地 rules upsert + 门#2 缓存）。

refresh_all 用 mock conn（DB upsert 仅断言被调）；门#2 fresh_enabled 是进程内缓存，无需 DB。
U3 不可用 → 降级保留本地缓存（PRD §6.1）。load() 异步读 bot8p_alert_rules。
"""

from __future__ import annotations

import pytest

from apps.bot8p.alerts import store as store_mod
from apps.bot8p.alerts import threshold_cache
from apps.bot8p.upstream import threshold_client


class _FakeConn:
    def __init__(self) -> None:
        self.upserts: list[tuple] = []

    async def execute(self, sql: str, *args):
        self.upserts.append(args)

    async def fetch(self, sql: str, *args):
        return [{"rule_type": "revenue_drop", "threshold_json": {"drop_ratio": 0.1}}]


@pytest.fixture(autouse=True)
def _clear_cache():
    threshold_cache._cache.clear()
    yield
    threshold_cache._cache.clear()


async def test_refresh_all_populates_gate2_cache_from_u3():
    conn = _FakeConn()
    await threshold_cache.refresh_all(conn, ["S1"])
    # fixture 默认 3 规则 enabled=true → 门#2 缓存为 True
    assert threshold_cache.fresh_enabled("S1", "device_offline") is True
    assert threshold_cache.fresh_enabled("S1", "revenue_drop") is True
    assert threshold_cache.fresh_enabled("S1", "occupancy_anomaly") is True
    assert len(conn.upserts) == 3  # 每规则一次 upsert


async def test_refresh_all_disables_when_u3_disables(monkeypatch):
    async def _disabled(site_id):
        return {"site_id": site_id, "thresholds": [
            {"rule_type": "revenue_drop", "enabled": False, "drop_ratio": 0.1, "revenue_floor": 200}]}

    monkeypatch.setattr(threshold_client, "get_thresholds", _disabled)
    conn = _FakeConn()
    await threshold_cache.refresh_all(conn, ["S1"])
    assert threshold_cache.fresh_enabled("S1", "revenue_drop") is False


async def test_refresh_all_degrades_when_u3_unavailable(monkeypatch):
    # 先放一个本地缓存值，再让 U3 抛错 —— refresh_all 应吞错不动缓存（降级）。
    threshold_cache.put("S1", "revenue_drop", True)

    async def _boom(site_id):
        raise RuntimeError("U3 5xx")

    monkeypatch.setattr(threshold_client, "get_thresholds", _boom)
    conn = _FakeConn()
    await threshold_cache.refresh_all(conn, ["S1"])  # 不抛
    assert threshold_cache.fresh_enabled("S1", "revenue_drop") is True  # 保留旧值


async def test_refresh_all_strips_meta_keys_from_threshold_json(monkeypatch):
    # refresh_all 传给 upsert_rule 的 threshold_json 不含 rule_type / enabled（仅纯阈值参数）。
    captured: list[dict] = []

    async def _spy(conn, store_id, rule_type, enabled, threshold_json):
        captured.append(threshold_json)

    monkeypatch.setattr(store_mod, "upsert_rule", _spy)
    await threshold_cache.refresh_all(_FakeConn(), ["S1"])
    assert captured  # 有调用
    for tj in captured:
        assert "rule_type" not in tj and "enabled" not in tj


async def test_load_reads_threshold_json_per_rule(monkeypatch):
    async def _get_conn():
        return _FakeConn()

    monkeypatch.setattr(store_mod, "get_conn", _get_conn)
    out = await threshold_cache.load("S1")
    assert out == {"revenue_drop": {"drop_ratio": 0.1}}


async def test_load_deserializes_jsonb_string(monkeypatch):
    # asyncpg 取回 JSONB 是 str（本仓无 codec）—— load 必须 json.loads，否则规则全走默认值。
    class _StrConn:
        async def fetch(self, sql, *args):
            return [{"rule_type": "revenue_drop", "threshold_json": '{"drop_ratio": 0.25}'}]

    async def _get_conn():
        return _StrConn()

    monkeypatch.setattr(store_mod, "get_conn", _get_conn)
    out = await threshold_cache.load("S1")
    assert out == {"revenue_drop": {"drop_ratio": 0.25}}  # 反序列化成 dict，非保留 str
    assert isinstance(out["revenue_drop"], dict)
