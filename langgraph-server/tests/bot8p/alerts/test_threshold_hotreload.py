"""threshold 热加载（U3 → 本地 rules upsert + 门#2 缓存）。

refresh_all 用 mock conn（DB upsert 仅断言被调）；门#2 fresh_enabled 是进程内缓存，无需 DB。
U3 不可用 → 降级保留本地缓存（PRD §6.1）。load() 异步读 bot8p_alert_rules。
"""

from __future__ import annotations

import pytest

from apps.bot8p.alerts import store as store_mod
from apps.bot8p.alerts import threshold_cache
from apps.bot8p.upstream import threshold_client


async def _noop_release(conn):
    """get_conn 被打桩成返回 fake 连接时，配套把 release_conn 打成 no-op：

    threshold_cache.load 的 finally 会 release_conn(conn)；真 release_conn 会 await get_pool()
    （CI 真 PG 下会顺手建一个真池），对纯单测是多余副作用。no-op 掉即可。
    """
    return None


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


def test_ttl_covers_refresh_interval_no_dead_window(monkeypatch):
    """PR166 P1 回归：缓存 TTL 必须覆盖整个刷新周期（threshold_refresh_tick=3600s + jitter），
    否则两次小时级刷新之间出现死窗口 → fresh_enabled 恒 False → 告警绝大多数时间不触发。

    断言：一条缓存项在远超旧 60s（取刷新周期 3600s 后某刻）仍新鲜。
    """
    import time as _time

    base = 1000.0
    monkeypatch.setattr(_time, "monotonic", lambda: base)
    threshold_cache.put("S1", "revenue_drop", True)
    # 模拟 1 小时后下一次刷新尚未到来（3600s）—— 旧 60s TTL 下这里会 False
    monkeypatch.setattr(_time, "monotonic", lambda: base + 3600.0)
    assert threshold_cache.fresh_enabled("S1", "revenue_drop") is True
    # 远超刷新周期 + 余量（>3900s）后才过期
    monkeypatch.setattr(_time, "monotonic", lambda: base + 4000.0)
    assert threshold_cache.fresh_enabled("S1", "revenue_drop") is False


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
    monkeypatch.setattr(store_mod, "release_conn", _noop_release)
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
    monkeypatch.setattr(store_mod, "release_conn", _noop_release)
    out = await threshold_cache.load("S1")
    assert out == {"revenue_drop": {"drop_ratio": 0.25}}  # 反序列化成 dict，非保留 str
    assert isinstance(out["revenue_drop"], dict)
