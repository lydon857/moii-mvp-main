"""store.list_recent_alerts —— GET /api/alerts 的只读查询层（集成，需 alert_db）。"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta

import pytest

from apps.bot8p.alerts.store import list_recent_alerts

NOW = datetime(2026, 5, 26, 8, 0, tzinfo=timezone.utc)


async def _seed(conn, *, alert_id, store_id, push_status, triggered_at, rule_type="device_offline",
                deeplink="/stores/S1/devices/PC1", body="17号机离线"):
    await conn.execute(
        "INSERT INTO bot8p_alert_events "
        "(alert_id, store_id, rule_type, dedup_key_hash, severity, title, body, "
        " triggered_at, push_status, payload_json) "
        "VALUES ($1,$2,$3,repeat('a',64),'warning','标题',$4,$5,$6,$7::jsonb)",
        alert_id, store_id, rule_type, body, triggered_at, push_status,
        f'{{"deeplink":"{deeplink}"}}',
    )


@pytest.mark.asyncio
async def test_returns_only_pending_sent_failed_for_store(alert_db):
    await _seed(alert_db, alert_id="a_sent", store_id="S1", push_status="sent", triggered_at=NOW)
    await _seed(alert_db, alert_id="a_pend", store_id="S1", push_status="pending", triggered_at=NOW - timedelta(minutes=1))
    await _seed(alert_db, alert_id="a_dedup", store_id="S1", push_status="deduped", triggered_at=NOW)
    await _seed(alert_db, alert_id="a_agg", store_id="S1", push_status="aggregated", triggered_at=NOW)
    await _seed(alert_db, alert_id="a_other", store_id="S2", push_status="sent", triggered_at=NOW)

    rows = await list_recent_alerts(alert_db, store_ids=["S1"], since=None, limit=50)
    ids = {r["alert_id"] for r in rows}
    assert ids == {"a_sent", "a_pend"}          # 排除 deduped/aggregated 与 S2


@pytest.mark.asyncio
async def test_ordered_desc_and_extracts_deeplink(alert_db):
    await _seed(alert_db, alert_id="old", store_id="S1", push_status="sent", triggered_at=NOW - timedelta(hours=2))
    await _seed(alert_db, alert_id="new", store_id="S1", push_status="sent", triggered_at=NOW,
                deeplink="/stores/S1/kpi")
    rows = await list_recent_alerts(alert_db, store_ids=["S1"], since=None, limit=50)
    assert [r["alert_id"] for r in rows] == ["new", "old"]   # triggered_at DESC
    assert rows[0]["deeplink"] == "/stores/S1/kpi"           # payload_json->>'deeplink'


@pytest.mark.asyncio
async def test_since_filters_older(alert_db):
    await _seed(alert_db, alert_id="before", store_id="S1", push_status="sent", triggered_at=NOW - timedelta(minutes=10))
    await _seed(alert_db, alert_id="after", store_id="S1", push_status="sent", triggered_at=NOW + timedelta(minutes=10))
    rows = await list_recent_alerts(alert_db, store_ids=["S1"], since=NOW, limit=50)
    assert [r["alert_id"] for r in rows] == ["after"]


@pytest.mark.asyncio
async def test_limit_caps_rows(alert_db):
    for i in range(5):
        await _seed(alert_db, alert_id=f"a{i}", store_id="S1", push_status="sent",
                    triggered_at=NOW - timedelta(minutes=i))
    rows = await list_recent_alerts(alert_db, store_ids=["S1"], since=None, limit=3)
    assert len(rows) == 3


@pytest.mark.asyncio
async def test_multi_store_scope(alert_db):
    await _seed(alert_db, alert_id="s1", store_id="S1", push_status="sent", triggered_at=NOW)
    await _seed(alert_db, alert_id="s2", store_id="S2", push_status="sent", triggered_at=NOW)
    await _seed(alert_db, alert_id="s3", store_id="S3", push_status="sent", triggered_at=NOW)
    rows = await list_recent_alerts(alert_db, store_ids=["S1", "S2"], since=None, limit=50)
    assert {r["alert_id"] for r in rows} == {"s1", "s2"}


@pytest.mark.asyncio
async def test_empty_store_ids_returns_empty(alert_db):
    await _seed(alert_db, alert_id="s1", store_id="S1", push_status="sent", triggered_at=NOW)
    rows = await list_recent_alerts(alert_db, store_ids=[], since=None, limit=50)
    assert rows == []


@pytest.mark.asyncio
async def test_since_boundary_is_exclusive(alert_db):
    # 行恰好等于 since 应被排除（filter 用 triggered_at > $2 严格大于）
    await _seed(alert_db, alert_id="at_since", store_id="S1", push_status="sent", triggered_at=NOW)
    rows = await list_recent_alerts(alert_db, store_ids=["S1"], since=NOW, limit=50)
    assert rows == []
