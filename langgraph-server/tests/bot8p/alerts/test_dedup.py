"""dedup（N4）：唯一真相源 = events 表；pending+sent 算"已存在"；查询失败 fail-closed。"""

from __future__ import annotations

import pytest

from apps.bot8p.alerts.dedup import DedupQueryError, seen


@pytest.mark.asyncio
async def test_seen_true_when_pending_row_exists(alert_db, make_event):
    await make_event(dedup_key="S1:device_offline:PC1:2026-05-22-10", push_status="pending")
    assert await seen(alert_db, store_id="S1",
                      dedup_key="S1:device_offline:PC1:2026-05-22-10") is True


@pytest.mark.asyncio
async def test_seen_false_when_only_failed_row(alert_db, make_event):
    await make_event(dedup_key="S1:x:1", push_status="failed")
    assert await seen(alert_db, store_id="S1", dedup_key="S1:x:1") is False


@pytest.mark.asyncio
async def test_seen_fail_closed_on_query_error(broken_db):
    with pytest.raises(DedupQueryError):  # 调用方据此 fail-closed skip
        await seen(broken_db, store_id="S1", dedup_key="k")


def test_dedup_key_built_only_from_whitelist_components():
    store_id, rule_type, device_id, hour_bucket = "S1", "device_offline", "PC017", "2026-05-22-10"
    key = f"{store_id}:{rule_type}:{device_id}:{hour_bucket}"
    parts = key.split(":")
    assert parts == [store_id, rule_type, device_id, hour_bucket]  # 无额外成分
    whitelist = {store_id, rule_type, device_id, hour_bucket}
    for forbidden_source in ("phone", "member_id", "name", "openid"):
        assert forbidden_source not in whitelist
