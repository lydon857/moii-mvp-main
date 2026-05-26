"""Step 45：recovery 续推 + 乐观认领语义。

- 纯单测（无 DB，本地必跑）：update_status_optimistic 用 fake conn 验证
  'UPDATE 1' → True（本 worker 认领）、'UPDATE 0' → False（已被他人发出）；
  以及 _row_to_event 从行重建 AlertEvent；以及 run_recovery_tick 只在认领成功时写 audit。
- DB-backed（alert_db / audit_db，CI 验证）：插一行 failed/stale-pending，跑 recovery，
  断言变 sent 且不双推。本地 DB 认证暂不可用 → 标 CI-deferred（不伪绿）。
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from apps.bot8p.alerts import engine as eng
from apps.bot8p.alerts import push as push_mod
from apps.bot8p.alerts import store as store_mod
from apps.bot8p.alerts.push import PushResult


# ─────────────────────────── 纯单测（本地必跑）───────────────────────────


class _FakeConn:
    """记录 UPDATE 调用并按预置 status_tag 回应；fetch 返回预置行。"""

    def __init__(self, update_tag: str = "UPDATE 1", rows: list | None = None):
        self._update_tag = update_tag
        self._rows = rows or []
        self.execute_calls: list[tuple] = []

    async def execute(self, sql: str, *args):
        self.execute_calls.append((sql, args))
        if sql.strip().upper().startswith("UPDATE"):
            return self._update_tag
        return "INSERT 0 1"

    async def fetch(self, sql: str, *args):
        return self._rows


def _result(status: str = "sent") -> PushResult:
    return PushResult(status, "push_x", ["app"], None if status == "sent" else "4xx")


async def _noop_release(conn):
    """借入连接（fixture/fake）不该被 tick 的 finally 释放回池。

    run_recovery_tick 用 get_conn() 取连接、finally release_conn() 还连接。测试把 get_conn
    打桩成「返回 fixture/fake 连接」时，必须同时把 release_conn 打成 no-op —— 否则 tick 会把
    fixture 持有的事务连接 release 回池（mid-transaction），fixture teardown 的 pool.close()
    会一直等这条连接归还 → 60s 超时挂死（CI 真 PG 才暴露，本地无 PG 不复现）。
    """
    return None


@pytest.mark.asyncio
async def test_optimistic_claim_returns_true_on_update_1():
    conn = _FakeConn(update_tag="UPDATE 1")
    row = {"alert_id": "alt_1"}
    assert await store_mod.update_status_optimistic(conn, row, _result("sent")) is True


@pytest.mark.asyncio
async def test_optimistic_claim_returns_false_when_already_taken():
    conn = _FakeConn(update_tag="UPDATE 0")
    row = {"alert_id": "alt_1"}
    assert await store_mod.update_status_optimistic(conn, row, _result("sent")) is False


def test_affected_rows_parsing():
    assert store_mod._affected_rows("UPDATE 1") == 1
    assert store_mod._affected_rows("UPDATE 0") == 0
    assert store_mod._affected_rows("UPDATE 3") == 3
    assert store_mod._affected_rows(None) == 0
    assert store_mod._affected_rows("garbage") == 0


def _row(**over):
    base = {
        "rule_type": "device_offline",
        "severity": "warning",
        "title": "设备离线",
        "body": "POS-1 离线",
        "store_id": "S1",
        "alert_id": "alt_1",
        "triggered_at": datetime(2026, 5, 25, tzinfo=timezone.utc),
        "push_id": None,
        "channels_succeeded": None,
        "last_error": None,
        "payload_json": {
            "dedup_key": "S1:device_offline:dev1",
            "deeplink": "/d",
            "body_template": "{name} 离线",
            "body_params": {"name": "POS-1"},
            "snapshot": {"site_id": "S1"},
        },
    }
    base.update(over)
    return base


def test_row_to_event_reconstructs_from_dict_payload():
    ev = eng._row_to_event(_row())
    assert ev.alert_id == "alt_1"
    assert ev.dedup_key == "S1:device_offline:dev1"
    assert ev.body_template == "{name} 离线"
    assert ev.snapshot == {"site_id": "S1"}


def test_row_to_event_handles_json_string_payload():
    import json

    row = _row()
    row["payload_json"] = json.dumps(row["payload_json"])
    ev = eng._row_to_event(row)
    assert ev.deeplink == "/d"
    assert ev.body_params == {"name": "POS-1"}


@pytest.mark.asyncio
async def test_recovery_audits_only_when_claimed(monkeypatch):
    """认领成功 → 写 audit；认领失败（他人已发）→ 不写 audit（防双写）。"""
    rows = [_row(alert_id="alt_a"), _row(alert_id="alt_b")]
    conn = _FakeConn(rows=rows)

    async def _get_conn():
        return conn

    monkeypatch.setattr(store_mod, "get_conn", _get_conn)
    monkeypatch.setattr(store_mod, "release_conn", _noop_release)

    async def _send(ev, client, **k):
        return _result("sent")

    monkeypatch.setattr(push_mod, "send", _send)

    # alt_a 认领成功，alt_b 已被他人发出
    claimed = {"alt_a": True, "alt_b": False}

    async def _optimistic(c, row, result):
        return claimed[row["alert_id"]]

    monkeypatch.setattr(store_mod, "update_status_optimistic", _optimistic)

    audited: list[str] = []

    async def _audit(c, ev, tick_id, status):
        audited.append(ev.alert_id)
        assert tick_id.startswith("recovery:")

    monkeypatch.setattr(eng, "_audit_alert_push", _audit)

    await eng.run_recovery_tick(datetime(2026, 5, 25, tzinfo=timezone.utc))

    assert audited == ["alt_a"]  # 只对认领成功的写 audit


@pytest.mark.asyncio
async def test_recovery_select_caps_failed_retries(monkeypatch):
    """U4 死信：recovery SELECT 须按 retry_count < _MAX_RECOVERY_ATTEMPTS 过滤 failed 行，
    且把上限作为参数绑定 —— 超过上限的 failed 行不再被选中续推（终态/死信）。"""

    class _CapturingConn:
        def __init__(self):
            self.fetch_calls: list[tuple] = []

        async def fetch(self, sql: str, *args):
            self.fetch_calls.append((sql, args))
            return []  # 无行可推 → 不进 push/audit 路径

    conn = _CapturingConn()

    async def _get_conn():
        return conn

    monkeypatch.setattr(store_mod, "get_conn", _get_conn)
    monkeypatch.setattr(store_mod, "release_conn", _noop_release)

    await eng.run_recovery_tick(datetime(2026, 5, 25, tzinfo=timezone.utc))

    assert len(conn.fetch_calls) == 1
    sql, args = conn.fetch_calls[0]
    assert "retry_count < $1" in sql
    assert "FOR UPDATE" not in sql  # FIX 3：去 FOR UPDATE SKIP LOCKED 死防御
    assert args == (eng._MAX_RECOVERY_ATTEMPTS,)


@pytest.mark.asyncio
async def test_concurrent_recovery_claims_once_and_pushes_stable_idempotency_key():
    """PR166 P1：两路续推方并发选中同一行时——

    - 推送层：两路都会推一次（认领在 push 之后），但 payload 的 alert_id 幂等键对该行稳定一致，
      U4 据此去重，重复推送不产生重复通知；
    - DB/audit 层：原子认领仅一方成功（UPDATE 命中 1 行），另一方 'UPDATE 0' 不再写 audit。

    用纯单测模拟：同一行被两个 worker 各自 push + 乐观认领；第一次 'UPDATE 1'、其后 'UPDATE 0'。
    """
    row = _row(alert_id="alt_dup")

    pushed_keys: list[str] = []

    async def _send(ev):
        pushed_keys.append(ev.alert_id)  # 推送层用的幂等键
        return _result("sent")

    # 第一次认领成功，之后行已变 sent → 认领失败（'UPDATE 0'）
    tags = iter(["UPDATE 1", "UPDATE 0"])

    class _RaceConn:
        async def execute(self, sql, *args):
            return next(tags)

    conn = _RaceConn()
    audited: list[str] = []

    # worker A 与 worker B 各跑一遍「push → 乐观认领 →（认领成功才 audit）」
    for _ in range(2):
        ev = eng._row_to_event(row)
        result = await _send(ev)
        if await store_mod.update_status_optimistic(conn, row, result):
            audited.append(eng._replace_push_fields(ev, result).alert_id)

    assert pushed_keys == ["alt_dup", "alt_dup"]  # 两路都推，但幂等键稳定一致
    assert audited == ["alt_dup"]                 # 仅认领成功的一方写 audit（防双写）


# ─────────────────────────── DB-backed（CI 验证）───────────────────────────


@pytest.mark.asyncio
async def test_recovery_promotes_failed_to_sent(audit_db, monkeypatch):
    """插一行 failed 事件 → recovery → 行变 sent 且只推一次。

    只用 audit_db 这一个建表 fixture（它已建 3 告警表 + audit）并直接 INSERT 种子行——
    不要再叠加 make_event（依赖 alert_db）：两个 fixture 各开事务跑 CREATE TABLE IF NOT EXISTS
    会在同一张表上抢锁，单事件循环下互等成死锁 → 60s 超时挂死（CI bot8p matrix 实测）。
    种子行经 audit_db 同一连接写入，run_recovery_tick 的 get_conn 也打桩成它，
    故 SELECT 与种子在同一事务内可见。
    """
    from apps.bot8p.alerts.dedup import dedup_key_hash

    await audit_db.execute(
        "INSERT INTO bot8p_alert_events "
        "(alert_id, store_id, rule_type, dedup_key_hash, severity, title, body, "
        " triggered_at, push_status, retry_count, payload_json) "
        "VALUES ($1,$2,$3,$4,'warning','t','b',NOW(),'failed',0,$5::jsonb)",
        "alt_recovery_1", "S1", "device_offline",
        dedup_key_hash("S1:device_offline:dev1"),
        '{"dedup_key":"S1:device_offline:dev1","deeplink":"/d",'
        '"body_template":"{name} 离线","body_params":{"name":"POS-1"},'
        '"snapshot":{"site_id":"S1"}}',
    )

    async def _get_conn():
        return audit_db

    monkeypatch.setattr(store_mod, "get_conn", _get_conn)
    monkeypatch.setattr(store_mod, "release_conn", _noop_release)

    pushed: list[str] = []

    async def _send(ev, client, **k):
        pushed.append(ev.alert_id)
        return PushResult("sent", "push_ok", ["app"], None)

    monkeypatch.setattr(push_mod, "send", _send)

    await eng.run_recovery_tick(datetime.now(timezone.utc))

    row = await audit_db.fetchrow(
        "SELECT push_status FROM bot8p_alert_events WHERE alert_id=$1",
        "alt_recovery_1",
    )
    assert row["push_status"] == "sent"
    assert pushed == ["alt_recovery_1"]  # 只推一次

    # 二次 recovery 不应再推（已 sent，乐观认领返回 False）
    pushed.clear()
    await eng.run_recovery_tick(datetime.now(timezone.utc))
    assert pushed == []
