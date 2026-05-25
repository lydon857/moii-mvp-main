"""opt-in 双门：门#2 threshold_cache.fresh_enabled —— 新鲜(≤60s)才放行，过期保守关。

门#1（list_opt_in_stores 仅返回 enabled 店）是 DB-backed，单列于 test_engine_c8/此文件底部，
本地无 PG 会 error，CI bot8p 矩阵跑绿。纯门#2 测试不依赖 DB，恒可本地跑。
"""

from __future__ import annotations

import pytest

from apps.bot8p.alerts import threshold_cache


@pytest.fixture(autouse=True)
def _clear_cache():
    threshold_cache._cache.clear()
    yield
    threshold_cache._cache.clear()


def test_fresh_enabled_false_before_any_put():
    assert threshold_cache.fresh_enabled("S1", "device_offline") is False


def test_fresh_enabled_reflects_put_false_immediately():
    threshold_cache.put("S1", "device_offline", False)
    assert threshold_cache.fresh_enabled("S1", "device_offline") is False


def test_fresh_enabled_true_after_put_true():
    threshold_cache.put("S1", "device_offline", True)
    assert threshold_cache.fresh_enabled("S1", "device_offline") is True


def test_fresh_enabled_false_after_ttl_expiry(monkeypatch):
    # put@t=1000 enabled=True；读@t=1000+TTL+1 → 过期 → False（保守，宁可漏不可误推）
    clock = {"t": 1000.0}
    monkeypatch.setattr(threshold_cache.time, "monotonic", lambda: clock["t"])
    threshold_cache.put("S1", "device_offline", True)
    clock["t"] = 1000.0 + threshold_cache._TTL_S + 1.0
    assert threshold_cache.fresh_enabled("S1", "device_offline") is False


def test_fresh_enabled_true_within_ttl(monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(threshold_cache.time, "monotonic", lambda: clock["t"])
    threshold_cache.put("S1", "device_offline", True)
    clock["t"] = 1000.0 + threshold_cache._TTL_S - 0.1  # 仍在窗口内
    assert threshold_cache.fresh_enabled("S1", "device_offline") is True


def test_invalidate_drops_entry(monkeypatch):
    threshold_cache.put("S1", "device_offline", True)
    threshold_cache.invalidate("S1", "device_offline")
    assert threshold_cache.fresh_enabled("S1", "device_offline") is False


# ── 门#1（DB-backed；本地无 PG → error，CI 跑绿）──────────────────


@pytest.mark.asyncio
async def test_list_opt_in_stores_returns_only_enabled(alert_db):
    from apps.bot8p.alerts.store import list_opt_in_stores

    await alert_db.execute(
        "INSERT INTO bot8p_alert_rules (store_id, rule_type, enabled, threshold_json) "
        "VALUES ('ENABLED_STORE','device_offline',TRUE,'{}'::jsonb), "
        "       ('DISABLED_STORE','device_offline',FALSE,'{}'::jsonb)"
    )
    stores = await list_opt_in_stores(alert_db)
    assert "ENABLED_STORE" in stores
    assert "DISABLED_STORE" not in stores
