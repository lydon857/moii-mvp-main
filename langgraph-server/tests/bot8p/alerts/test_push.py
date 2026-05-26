import pytest
from datetime import datetime, timezone
from apps.bot8p.alerts.push import send, render_and_sanitize, PushResult
from apps.bot8p.alerts.rules.base import AlertEvent


def _event(alert_id="alt_20260522_0001") -> AlertEvent:
    return AlertEvent(
        rule_type="device_offline", dedup_key="S1:device_offline:PC1:2026-05-22-10",
        severity="warning", title="PC1号机已离线",
        body_template="{device_no}已超过{minutes}分钟无心跳。",
        body_params={"device_no": "PC1号机", "minutes": 120},
        deeplink="/stores/S1/devices/PC1", snapshot={"site_id": "S001"},
        store_id="S1", alert_id=alert_id,
        triggered_at=datetime(2026, 5, 22, 10, 30, tzinfo=timezone.utc),
    )


def test_render_masks_pii_and_escapes():
    body = render_and_sanitize("用户 13800138000 设备 <script>alert(1)</script> 离线", {})
    assert "13800138000" not in body
    assert "<script>" not in body


def test_render_strips_newline_and_carriage_return():
    """日志/注入加固：换行与回车须被剥除，防止伪造日志行/头注入。"""
    out = render_and_sanitize("line1\nline2\r\nline3", {})
    assert "\n" not in out and "\r" not in out


@pytest.mark.asyncio
async def test_http_200_success_false_treated_as_failed(monkeypatch):
    async def fake_push(p): return {"success": False, "reason": "channel_down"}
    monkeypatch.setattr("apps.bot8p.alerts.push._client_push", fake_push)
    res = await send(_event(), client=None)
    assert res.status == "failed"


@pytest.mark.asyncio
async def test_alert_id_is_idempotency_key(monkeypatch):
    captured = {}
    async def fake_push(p): captured.update(p); return {"success": True, "push_id": "x",
                                                        "channels_succeeded": ["wechat"]}
    monkeypatch.setattr("apps.bot8p.alerts.push._client_push", fake_push)
    await send(_event(alert_id="alt_20260522_0001"), client=None)
    assert captured["alert_id"] == "alt_20260522_0001"


@pytest.mark.asyncio
async def test_retry_3_times_then_failed(monkeypatch):
    calls = {"n": 0}
    async def fake_push(p):
        calls["n"] += 1
        raise TimeoutError()
    monkeypatch.setattr("apps.bot8p.alerts.push._client_push", fake_push)
    res = await send(_event(), client=None, _retry_sleeps=(0, 0, 0))
    assert res.status == "failed" and calls["n"] == 3


@pytest.mark.asyncio
async def test_success_returns_push_result_fields(monkeypatch):
    async def fake_push(p): return {"success": True, "push_id": "p9",
                                    "channels_succeeded": ["wechat", "sms"]}
    monkeypatch.setattr("apps.bot8p.alerts.push._client_push", fake_push)
    res = await send(_event(), client=None)
    assert res.status == "sent"
    assert res.push_id == "p9"
    assert res.channels_succeeded == ["wechat", "sms"]
    assert res.reason is None


@pytest.mark.asyncio
async def test_render_error_returns_failed_without_crashing(monkeypatch):
    """P2.2：body_template 缺参不再抛异常炸 tick —— 转 failed（reason=render_error）、不触达上游。"""
    called = {"n": 0}

    async def fake_push(p):
        called["n"] += 1
        return {"success": True}

    monkeypatch.setattr("apps.bot8p.alerts.push._client_push", fake_push)
    from dataclasses import replace
    bad = replace(_event(), body_params={})  # 缺 device_no/minutes
    res = await send(bad, client=None)
    assert res.status == "failed"
    assert res.reason == "render_error"
    assert called["n"] == 0  # 渲染失败不调用上游


@pytest.mark.asyncio
async def test_injected_client_is_used_over_default(monkeypatch):
    """P2.1：传入 client 时走注入的 callable，不再固定走 _client_push（real client / 测试隔离）。"""
    async def default_push(p):
        raise AssertionError("默认 _client_push 不应被调用")

    monkeypatch.setattr("apps.bot8p.alerts.push._client_push", default_push)

    injected_calls = {"n": 0}

    async def injected(p):
        injected_calls["n"] += 1
        return {"success": True, "push_id": "inj", "channels_succeeded": ["app"]}

    res = await send(_event(), client=injected)
    assert res.status == "sent" and res.push_id == "inj"
    assert injected_calls["n"] == 1


@pytest.mark.asyncio
async def test_non_retriable_reason_breaks_without_retry(monkeypatch):
    calls = {"n": 0}
    async def fake_push(p):
        calls["n"] += 1
        return {"success": False, "reason": "4xx"}
    monkeypatch.setattr("apps.bot8p.alerts.push._client_push", fake_push)
    res = await send(_event(), client=None, _retry_sleeps=(0, 0, 0))
    assert res.status == "failed"
    assert calls["n"] == 1
