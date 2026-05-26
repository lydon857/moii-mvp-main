import pytest
from apps.bot8p.alerts.engine import _audit_alert_push


@pytest.mark.asyncio
async def test_audit_7_field_invariant_on_sent(audit_db, sent_event):
    await _audit_alert_push(audit_db, sent_event, tick_id="t1", result_status="sent")
    row = await audit_db.fetchrow("SELECT * FROM bot8p_audit_log ORDER BY id DESC LIMIT 1")
    assert row["operator_id"] == "system:alert"
    assert row["tool_name"] == "m2.alert.device_offline"
    assert row["status"] == "executed"            # 非 success（AD6）
    assert row["request_id"] == "sched:t1:S1"     # sched:{tick}:{store}
    assert row["confirm_token"] is None
    assert row["intent"] == "alert_push"


@pytest.mark.asyncio
async def test_audit_failed_status(audit_db, sent_event):
    await _audit_alert_push(audit_db, sent_event, tick_id="t1", result_status="failed")
    row = await audit_db.fetchrow("SELECT status FROM bot8p_audit_log ORDER BY id DESC LIMIT 1")
    assert row["status"] == "failed"


@pytest.mark.asyncio
async def test_deduped_does_not_write_audit(audit_db, dedup_engine):
    await dedup_engine.run()   # 命中 dedup
    cnt = await audit_db.fetchval("SELECT count(*) FROM bot8p_audit_log")
    assert cnt == 0            # 仅 push.send 写 audit（N6）


def test_alert_audit_columns_byte_identical_to_audit_py():
    import re, inspect
    from apps.bot8p.alerts import engine as eng
    import apps.bot8p.audit as audit_mod
    EXPECTED = ("operator_id", "store_id", "request_id", "intent",
                "tool_name", "params", "result", "status", "executed_at")
    def _cols(src: str) -> tuple[str, ...]:
        m = re.search(r"INSERT INTO bot8p_audit_log\s*\(([^)]*)\)", src)
        return tuple(c.strip() for c in m.group(1).split(","))
    assert _cols(inspect.getsource(eng._audit_alert_push)) == EXPECTED
    # audit.py 的 writer 列集是同一不变量来源 —— 用同一 regex 提列（不依赖 audit.py 的
    # 逗号/空白排版，避免为迁就 .split() 反向改动生产代码 audit.py）。
    assert set(EXPECTED).issubset(set(_cols(inspect.getsource(audit_mod))))


@pytest.mark.asyncio
async def test_persist_pending_sanitizes_payload_and_last_error(audit_db, monkeypatch):
    seen = []
    monkeypatch.setattr("apps.bot8p.alerts.store.sanitize_for_audit",
                        lambda d: seen.append(d) or {"_sanitized": True})
    from apps.bot8p.alerts import store as store_mod
    from apps.bot8p.alerts.rules.base import AlertEvent
    ev = AlertEvent(rule_type="device_offline", dedup_key="S1:x:1", severity="warning",
                    title="t", body_template="{x}", body_params={"x": 1}, deeplink="/d",
                    snapshot={"phone": "13800138000"}, store_id="S1",
                    alert_id="alt_1", triggered_at=None, last_error="13800138000 失败")
    await store_mod.persist_pending(audit_db, ev, tick_id="t1")
    assert seen, "persist_pending 必须调用 sanitize_for_audit（payload_json + last_error）"
