"""Step 40：pipeline 收口顺序不变量 —— persist → push → update → audit（N6）。

不依赖真实 DB / 上游：monkeypatch engine 的四个协作者记录调用顺序，驱动 _process_store
跑一条候选；并验证「push 之后、update 之前 crash」时持久化行仍为 pending。

为隔离掉 dedup/storm/threshold/snapshot 等前置，直接 monkeypatch 这些前置为最小桩，
让 _process_store 走到最终 `for cand in pending` 流水线。
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from apps.bot8p.alerts import engine as eng
from apps.bot8p.alerts import push as push_mod
from apps.bot8p.alerts import snapshot as snap_mod
from apps.bot8p.alerts import store as store_mod
from apps.bot8p.alerts import storm as storm_mod
from apps.bot8p.alerts import threshold_cache
from apps.bot8p.alerts.rules.base import AlertCandidate, AlertEvent
from apps.bot8p.alerts.push import PushResult


def _candidate() -> AlertCandidate:
    return AlertCandidate(
        rule_type="device_offline",
        dedup_key="S1:device_offline:dev1",
        severity="warning",
        title="设备离线",
        body_template="{name} 离线",
        body_params={"name": "POS-1"},
        deeplink="/d",
        snapshot={"site_id": "S1"},
    )


def _event() -> AlertEvent:
    return AlertEvent(
        rule_type="device_offline",
        dedup_key="S1:device_offline:dev1",
        severity="warning",
        title="设备离线",
        body_template="{name} 离线",
        body_params={"name": "POS-1"},
        deeplink="/d",
        snapshot={"site_id": "S1"},
        store_id="S1",
        alert_id="alt_x",
        triggered_at=datetime(2026, 5, 25, tzinfo=timezone.utc),
    )


def _stub_front_of_pipeline(monkeypatch, cand: AlertCandidate) -> None:
    """把 _process_store 走到最终流水线前的所有前置桩成直通，pending=[cand]。"""
    monkeypatch.setattr(store_mod, "to_site_id", lambda s: s)
    monkeypatch.setattr(store_mod, "in_business_hours", lambda s, now: True)
    monkeypatch.setattr(threshold_cache, "fresh_enabled", lambda s, t: t == "device_offline")

    async def _load(store_id):
        return {"device_offline": {}}

    monkeypatch.setattr(threshold_cache, "load", _load)

    async def _snap(*a, **k):
        return {"site_id": "S1"}

    monkeypatch.setattr(snap_mod, "load_snapshot", _snap)
    # 让所有规则 evaluate 只产出我们这条候选（device_offline 出 1 条，其余出空）
    for rule in eng._RULES:
        monkeypatch.setattr(
            rule, "evaluate",
            (lambda c: lambda snapshot, thresholds, now: [c])(cand)
            if rule.type == "device_offline"
            else (lambda snapshot, thresholds, now: []),
        )
    monkeypatch.setattr(storm_mod, "aggregate_if_storm", lambda pending, store_id: pending)


@pytest.mark.asyncio
async def test_persist_then_push_then_update(monkeypatch):
    cand = _candidate()
    _stub_front_of_pipeline(monkeypatch, cand)

    order: list[str] = []
    ev = _event()

    monkeypatch.setattr(store_mod, "assign_alert_id", lambda c, now: ev)

    async def _persist(conn, e, tick_id):
        order.append("persist_pending")

    async def _send(e, client, **k):
        order.append("push.send")
        return PushResult("sent", "push_x", ["app"], None)

    async def _update(conn, e, result):
        order.append("update_status")
        return e

    async def _audit(conn, e, tick_id, result_status):
        order.append("audit.write")

    # dedup.seen 直通（未命中）
    async def _seen(conn, store_id, dedup_key):
        return False

    monkeypatch.setattr(store_mod, "persist_pending", _persist)
    monkeypatch.setattr(push_mod, "send", _send)
    monkeypatch.setattr(store_mod, "update_status", _update)
    monkeypatch.setattr(eng, "_audit_alert_push", _audit)
    monkeypatch.setattr(eng.dedup, "seen", _seen)

    await eng._process_store(conn=object(), store_id="S1", tick_id="t1",
                             now=datetime(2026, 5, 25, tzinfo=timezone.utc))

    assert order == ["persist_pending", "push.send", "update_status", "audit.write"]


@pytest.mark.asyncio
async def test_storm_children_recorded_as_aggregated(monkeypatch):
    """N6/Step 44：风暴聚合时，N 个原始子候选各落一行 status='aggregated'（仅 events，
    不写 audit），聚合父候选随后走 persist→push→update。"""
    children = [
        AlertCandidate(
            rule_type="device_offline",
            dedup_key=f"S1:device_offline:dev{i}",
            severity="warning",
            title=f"设备{i} 离线",
            body_template="{name} 离线",
            body_params={"name": f"POS-{i}"},
            deeplink="/d",
            snapshot={"site_id": "S1"},
        )
        for i in range(4)  # 4 > storm_threshold(3) → 聚合
    ]

    # 前置桩：营业/门禁直通，threshold 直通，snapshot 直通；device_offline 规则吐 4 条子候选。
    monkeypatch.setattr(store_mod, "to_site_id", lambda s: s)
    monkeypatch.setattr(store_mod, "in_business_hours", lambda s, now: True)
    monkeypatch.setattr(threshold_cache, "fresh_enabled", lambda s, t: t == "device_offline")

    async def _load(store_id):
        return {"device_offline": {}}

    monkeypatch.setattr(threshold_cache, "load", _load)

    async def _snap(*a, **k):
        return {"site_id": "S1"}

    monkeypatch.setattr(snap_mod, "load_snapshot", _snap)
    for rule in eng._RULES:
        monkeypatch.setattr(
            rule, "evaluate",
            (lambda cs: lambda snapshot, thresholds, now: cs)(children)
            if rule.type == "device_offline"
            else (lambda snapshot, thresholds, now: []),
        )

    async def _seen(conn, store_id, dedup_key):
        return False

    monkeypatch.setattr(eng.dedup, "seen", _seen)

    recorded: list[tuple[str, str]] = []  # (dedup_key, status)

    async def _record(conn, cand, tick_id, status):
        recorded.append((cand.dedup_key, status))

    monkeypatch.setattr(store_mod, "record", _record)

    persisted: list[str] = []

    async def _persist(conn, e, tick_id):
        persisted.append(e.rule_type)

    monkeypatch.setattr(store_mod, "persist_pending", _persist)
    # assign_alert_id 用真实实现（store_id 取 dedup_key 前缀，alert_id 唯一）

    async def _send(e, client, **k):
        return PushResult("sent", "px", ["app"], None)

    monkeypatch.setattr(push_mod, "send", _send)

    async def _update(conn, e, result):
        return e

    monkeypatch.setattr(store_mod, "update_status", _update)

    async def _audit(conn, e, tick_id, result_status):
        return None

    monkeypatch.setattr(eng, "_audit_alert_push", _audit)

    await eng._process_store(conn=object(), store_id="S1", tick_id="t1",
                             now=datetime(2026, 5, 25, tzinfo=timezone.utc))

    # 4 个子候选都以 aggregated 落 events 行
    agg_children = [k for k, st in recorded if st == "aggregated"]
    assert sorted(agg_children) == sorted(c.dedup_key for c in children)
    # 聚合父候选走了 persist（storm_aggregated）
    assert "storm_aggregated" in persisted


@pytest.mark.asyncio
async def test_crash_between_push_and_update_leaves_pending(alert_db, monkeypatch):
    """push 之后抛错（update 未跑）→ 持久化行仍为 pending（recovery_tick 续推交给 Task E）。"""
    cand = _candidate()
    _stub_front_of_pipeline(monkeypatch, cand)
    monkeypatch.setattr(store_mod, "assign_alert_id",
                        lambda c, now: _event())

    async def _seen(conn, store_id, dedup_key):
        return False

    monkeypatch.setattr(eng.dedup, "seen", _seen)

    # push.send 抛错（模拟 push 与 update 之间 crash）
    async def _boom(e, client, **k):
        raise RuntimeError("crash after persist, before update")

    monkeypatch.setattr(push_mod, "send", _boom)

    with pytest.raises(RuntimeError):
        await eng._process_store(conn=alert_db, store_id="S1", tick_id="t1",
                                 now=datetime(2026, 5, 25, tzinfo=timezone.utc))

    row = await alert_db.fetchrow(
        "SELECT push_status FROM bot8p_alert_events ORDER BY id DESC LIMIT 1"
    )
    assert row is not None, "persist_pending 应已落一行 pending"
    assert row["push_status"] == "pending"
