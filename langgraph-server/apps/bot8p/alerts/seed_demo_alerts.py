"""开发便利：为演示/手测播种少量 opt-in 规则 + 样本事件（非生产代码）。

启用 demo 店的 device_offline 规则（经 store.upsert_rule），并插一条 pending 样本事件，
方便手动验证 run_alert_tick / run_recovery_tick。仅 dev 用途，__main__ 守卫执行。
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from apps.bot8p.alerts import store as store_mod
from apps.bot8p.alerts.dedup import dedup_key_hash

_DEMO_STORE = "DEMO_STORE"
_DEMO_THRESHOLD = {"offline_minutes": 10}


async def seed(conn: Any) -> None:
    """upsert 一条 enabled device_offline 规则 + 插一条 pending 样本事件。"""
    await store_mod.upsert_rule(
        conn,
        store_id=_DEMO_STORE,
        rule_type="device_offline",
        enabled=True,
        threshold_json=_DEMO_THRESHOLD,
    )
    now = datetime.now(timezone.utc)
    dedup_key = f"{_DEMO_STORE}:device_offline:demo-dev"
    payload = {
        "dedup_key": dedup_key,
        "deeplink": f"/stores/{_DEMO_STORE}/alerts",
        "body_template": "{name} 已离线",
        "body_params": {"name": "DEMO-POS"},
        "snapshot": {"site_id": _DEMO_STORE, "device_id": "demo-dev"},
    }
    await conn.execute(
        "INSERT INTO bot8p_alert_events "
        "(alert_id, store_id, rule_type, dedup_key_hash, severity, title, body, "
        " triggered_at, push_status, payload_json) "
        "VALUES ($1,$2,'device_offline',$3,'warning','演示离线告警','DEMO-POS 已离线',"
        " $4,'pending',$5::jsonb) "
        "ON CONFLICT (alert_id) DO NOTHING",
        f"alt_demo_{now.strftime('%Y%m%d%H%M%S')}",
        _DEMO_STORE,
        dedup_key_hash(dedup_key),
        now,
        json.dumps(payload, ensure_ascii=False),
    )


async def _main() -> None:
    conn = await store_mod.get_conn()
    try:
        await seed(conn)
    finally:
        await store_mod.release_conn(conn)  # 与 get_conn 配对释放（一致的泄漏纪律）


if __name__ == "__main__":  # pragma: no cover - dev 手动执行入口
    asyncio.run(_main())
