"""GET /api/alerts 端点单测（鉴权/越权/scope 兜底/since/limit/PII/错误）。
范式对齐 tests/bot8p/test_bot8p_main.py：ASGITransport + patch resolve_operator + mock store。"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from apps.bot8p.main import app, _rate_counters
from apps.bot8p.auth_operator import OperatorScope

_SCOPE = OperatorScope("op-test", ("S1", "S2"), "manager")
_HDR = {"Authorization": "Bearer ok", "X-Operator-Id": "op-test"}


def _fake_pool():
    pool = MagicMock()
    cm = pool.acquire.return_value
    cm.__aenter__ = AsyncMock(return_value=MagicMock())
    cm.__aexit__ = AsyncMock(return_value=False)
    return pool


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_missing_auth_401():
    with patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=None)):
        async with _client() as c:
            resp = await c.get("/api/alerts")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_no_store_id_scopes_to_operator_stores():
    """安全不变量：不传 store_id → 查询 store_ids = operator 全部 scope，绝不越界。"""
    _rate_counters.clear()
    spy = AsyncMock(return_value=[])
    with (
        patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_SCOPE)),
        patch("apps.bot8p.main.get_pool", new=AsyncMock(return_value=_fake_pool())),
        patch("apps.bot8p.main._alert_store.list_recent_alerts", new=spy),
    ):
        async with _client() as c:
            resp = await c.get("/api/alerts", headers=_HDR)
    assert resp.status_code == 200
    assert spy.await_args.kwargs["store_ids"] == ["S1", "S2"]


@pytest.mark.asyncio
async def test_store_id_in_scope_narrows():
    _rate_counters.clear()
    spy = AsyncMock(return_value=[])
    with (
        patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_SCOPE)),
        patch("apps.bot8p.main.get_pool", new=AsyncMock(return_value=_fake_pool())),
        patch("apps.bot8p.main._alert_store.list_recent_alerts", new=spy),
    ):
        async with _client() as c:
            resp = await c.get("/api/alerts?store_id=S1", headers=_HDR)
    assert resp.status_code == 200
    assert spy.await_args.kwargs["store_ids"] == ["S1"]


@pytest.mark.asyncio
async def test_store_id_out_of_scope_403():
    with patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_SCOPE)):
        async with _client() as c:
            resp = await c.get("/api/alerts?store_id=S9", headers=_HDR)
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_invalid_since_400():
    _rate_counters.clear()
    with (
        patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_SCOPE)),
        patch("apps.bot8p.main.get_pool", new=AsyncMock(return_value=_fake_pool())),
        patch("apps.bot8p.main._alert_store.list_recent_alerts", new=AsyncMock(return_value=[])),
    ):
        async with _client() as c:
            resp = await c.get("/api/alerts?since=not-a-date", headers=_HDR)
    assert resp.status_code == 400
    assert resp.json()["error"] == "invalid_since"


@pytest.mark.asyncio
async def test_limit_clamped_to_200():
    _rate_counters.clear()
    spy = AsyncMock(return_value=[])
    with (
        patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_SCOPE)),
        patch("apps.bot8p.main.get_pool", new=AsyncMock(return_value=_fake_pool())),
        patch("apps.bot8p.main._alert_store.list_recent_alerts", new=spy),
    ):
        async with _client() as c:
            await c.get("/api/alerts?limit=9999", headers=_HDR)
    assert spy.await_args.kwargs["limit"] == 200


@pytest.mark.asyncio
async def test_success_envelope_and_pii_masked():
    _rate_counters.clear()
    from datetime import datetime, timezone
    row = {"alert_id": "a1", "store_id": "S1", "rule_type": "device_offline",
           "severity": "warning", "title": "客户13800138000反馈", "body": "联系13800138000处理",
           "triggered_at": datetime(2026, 5, 26, 8, 0, tzinfo=timezone.utc),
           "push_status": "sent", "deeplink": "/stores/S1/devices/PC1"}
    with (
        patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_SCOPE)),
        patch("apps.bot8p.main.get_pool", new=AsyncMock(return_value=_fake_pool())),
        patch("apps.bot8p.main._alert_store.list_recent_alerts", new=AsyncMock(return_value=[row])),
    ):
        async with _client() as c:
            resp = await c.get("/api/alerts", headers=_HDR)
    body = resp.json()
    assert body["success"] is True
    assert body["meta"] == {"count": 1, "limit": 50, "truncated": False}
    assert "13800138000" not in body["data"][0]["body"]
    assert "13800138000" not in body["data"][0]["title"]
    assert body["data"][0]["triggered_at"] == "2026-05-26T08:00:00+00:00"


@pytest.mark.asyncio
async def test_db_error_500_no_leak():
    _rate_counters.clear()
    with (
        patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_SCOPE)),
        patch("apps.bot8p.main.get_pool", new=AsyncMock(return_value=_fake_pool())),
        patch("apps.bot8p.main._alert_store.list_recent_alerts",
              new=AsyncMock(side_effect=RuntimeError("secret-table-internal"))),
    ):
        async with _client() as c:
            resp = await c.get("/api/alerts", headers=_HDR)
    assert resp.status_code == 500
    assert resp.json()["error"] == "alerts_unavailable"
    assert "secret-table-internal" not in resp.text


@pytest.mark.asyncio
async def test_read_uses_separate_rate_bucket():
    """轮询走独立 :read 桶，不消耗聊天 operator_id 桶。"""
    _rate_counters.clear()
    with (
        patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_SCOPE)),
        patch("apps.bot8p.main.get_pool", new=AsyncMock(return_value=_fake_pool())),
        patch("apps.bot8p.main._alert_store.list_recent_alerts", new=AsyncMock(return_value=[])),
    ):
        async with _client() as c:
            await c.get("/api/alerts", headers=_HDR)
    assert "op-test:read" in _rate_counters
    assert len(_rate_counters["op-test:read"]) == 1   # 这次 GET 命中读桶恰一次
    assert "op-test" not in _rate_counters             # 聊天桶未被这次 GET 触碰
    _rate_counters.clear()


@pytest.mark.asyncio
async def test_meta_truncated_true_when_rows_equal_limit():
    _rate_counters.clear()
    from datetime import datetime, timezone
    rows = [
        {"alert_id": f"a{i}", "store_id": "S1", "rule_type": "device_offline",
         "severity": "warning", "title": "标题", "body": "正文",
         "triggered_at": datetime(2026, 5, 26, 8, 0, tzinfo=timezone.utc),
         "push_status": "sent", "deeplink": None}
        for i in range(2)
    ]
    with (
        patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_SCOPE)),
        patch("apps.bot8p.main.get_pool", new=AsyncMock(return_value=_fake_pool())),
        patch("apps.bot8p.main._alert_store.list_recent_alerts", new=AsyncMock(return_value=rows)),
    ):
        async with _client() as c:
            resp = await c.get("/api/alerts?limit=2", headers=_HDR)
    body = resp.json()
    assert body["meta"] == {"count": 2, "limit": 2, "truncated": True}
    assert body["data"][0]["deeplink"] is None       # null deeplink 透传
