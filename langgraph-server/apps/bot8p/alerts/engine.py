"""主动告警 tick 编排（L2 编排层）。

C8（DEC-A）：背景告警链路经共享 operator_scope 设单店 system scope，逐店【串行】处理，
禁 asyncio.gather 跨店（N3 —— 防 ctxvar 跨店串台）。本文件只做编排：取店→设 scope→
评估规则→dedup→落 pending；数据访问在 store.py，业务在 dedup/threshold_cache/storm。

M2-T1 仅 device_offline；M2-T2 追加 revenue_drop / occupancy_anomaly + threshold 热加载。
DB pipeline 全路径在 M2-T3 测试（threshold_cache.load 读本地 rules 缓存，依赖 store.get_conn）。
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from typing import Any

from core.pii import sanitize_for_audit

from apps.bot8p.alerts import dedup
from apps.bot8p.alerts import push
from apps.bot8p.alerts import snapshot as snap_mod
from apps.bot8p.alerts import storm
from apps.bot8p.alerts import store as store_mod
from apps.bot8p.alerts import threshold_cache
from apps.bot8p.alerts.rules.base import AlertEvent, Rule, RuleError
from apps.bot8p.alerts.rules.device_offline import DeviceOfflineRule
from apps.bot8p.alerts.rules.occupancy_anomaly import OccupancyAnomalyRule
from apps.bot8p.alerts.rules.revenue_drop import RevenueDropRule
from apps.bot8p.auth_operator import OperatorScope
from apps.bot8p.scope import operator_scope

# 3 类规则纯函数；load_snapshot 按 enabled 集按需拉对应上游（U1/U2-h）。
_RULES: list[Rule] = [DeviceOfflineRule(), RevenueDropRule(), OccupancyAnomalyRule()]

# U4 死信上限：failed 行被 recovery 续推超过该次数后不再自动重推（视为终态/死信）。
# 这些行仍以 push_status='failed' 留在表里可被 oncall/看板查询，只是不再被 tick 轰炸上游。
_MAX_RECOVERY_ATTEMPTS = 5


def _new_tick_id(now: datetime) -> str:
    # 裸 tick token（不带 sched: 前缀）；sched:{tick}:{store} 前缀的唯一拼装方
    # 是 _audit_alert_push，避免双前缀。reconcile 仍据 request_id startswith("sched:") 区分调度来源。
    return f"alert:{now.strftime('%Y%m%dT%H%M%S')}"


async def _audit_alert_push(conn: Any, ev: Any, tick_id: str, result_status: str) -> None:
    """N6：仅 sent/failed 写。status 用底座枚举 executed/failed；request_id=sched:{tick}:{store}。

    params/result 是 JSONB 列 —— 与 audit.py 一致用 json.dumps + $n::jsonb 绑定。
    INSERT 列清单须与 audit.py 字节一致（test_alert_audit_columns_byte_identical_to_audit_py）。
    """
    await conn.execute(
        "INSERT INTO bot8p_audit_log (operator_id, store_id, request_id, intent, tool_name, params, result, status, executed_at) "
        "VALUES ($1,$2,$3,$4,$5,$6::jsonb,$7::jsonb,$8, NOW())",
        "system:alert", ev.store_id, f"sched:{tick_id}:{ev.store_id}", "alert_push",
        f"m2.alert.{ev.rule_type}",
        json.dumps(sanitize_for_audit({"snapshot": ev.snapshot}), ensure_ascii=False, default=str),
        json.dumps(
            sanitize_for_audit(
                {"event_status": result_status, "alert_id": ev.alert_id,
                 "push_id": ev.push_id, "channels_succeeded": ev.channels_succeeded,
                 "reason": ev.last_error}
            ),
            ensure_ascii=False, default=str,
        ),
        "executed" if result_status == "sent" else "failed",
    )


def _bg_scope(store_id: str) -> OperatorScope:
    return OperatorScope(operator_id="system:alert", store_ids=(store_id,), role="system")


async def run_alert_tick(now: datetime) -> None:
    tick_id = _new_tick_id(now)
    conn = await store_mod.get_conn()
    try:
        for store_id in await store_mod.list_opt_in_stores(conn):   # 门#1
            # C8 强制串行；禁 asyncio.gather 跨店（N3）。共享 async ctxmgr（DEC-A）。
            async with operator_scope(_bg_scope(store_id)):
                try:
                    await _process_store(conn, store_id, tick_id, now)
                except snap_mod.UpstreamError:
                    store_mod.metric_inc("bot8p_upstream_error_total", store_id)
                    continue                                        # 失败隔离，不写 audit
    finally:
        await store_mod.release_conn(conn)  # 与 get_conn 配对释放，避免每 tick 泄一条池连接


async def _process_store(conn: Any, store_id: str, tick_id: str, now: datetime) -> None:
    site_id = store_mod.to_site_id(store_id)
    if not store_mod.in_business_hours(store_id, now):
        return
    enabled = {r.type for r in _RULES if threshold_cache.fresh_enabled(store_id, r.type)}  # 门#2
    if not enabled:
        return
    # 门#1/#2 通过后才付 threshold 加载成本（两道门是廉价前置过滤，N3）
    thresholds = await threshold_cache.load(store_id)
    snapshot = await snap_mod.load_snapshot(store_id, site_id, enabled,
                                            in_business_hours=True, now=now)
    pending = []
    for rule in _RULES:
        if rule.type not in enabled:
            continue
        try:
            candidates = rule.evaluate(snapshot, thresholds.get(rule.type, {}), now)
        except RuleError:
            store_mod.metric_inc("bot8p_rule_exception_total", rule.type)
            continue
        for cand in candidates:
            try:
                if await dedup.seen(conn, store_id, cand.dedup_key):
                    await store_mod.record(conn, cand, tick_id, "deduped")
                    continue
            except dedup.DedupQueryError:
                store_mod.metric_inc("bot8p_dedup_query_error_total", store_id)
                continue                                            # fail-closed
            pending.append(cand)
    original_pending = pending
    pending = storm.aggregate_if_storm(pending, store_id)            # M2-T3 实装，T1 直通
    # N6/Step 44：风暴聚合后，被折叠的 N 个原始子候选须以 status='aggregated' 落 events 行
    # （仅 events，不写 audit）；聚合父候选随后照常走 persist→push→update→audit。
    if (
        len(pending) == 1
        and pending[0].rule_type == "storm_aggregated"
        and len(original_pending) > 1
        and original_pending[0].rule_type != "storm_aggregated"
    ):
        for child in original_pending:
            await store_mod.record(conn, child, tick_id, "aggregated")
    for cand in pending:
        ev = store_mod.assign_alert_id(cand, now)            # candidate → AlertEvent
        await store_mod.persist_pending(conn, ev, tick_id)   # ① pending; payload/last_error 过 sanitize
        result = await push.send(ev, client=None)            # ② U4 + 出口脱敏 + 幂等键(alert_id)
        ev = await store_mod.update_status(conn, ev, result)  # ③ sent|failed（回填新副本）
        await _audit_alert_push(conn, ev, tick_id, result.status)  # 仅 sent/failed (N6)


def _row_to_event(row: Any) -> AlertEvent:
    """DB 行 → AlertEvent：payload_json（dict 或 JSON 串）补 dedup_key/deeplink/文案/snapshot，
    其余字段取自标量列。供 recovery 续推重建事件。"""
    payload = row["payload_json"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    payload = payload or {}
    return AlertEvent(
        rule_type=row["rule_type"],
        dedup_key=payload.get("dedup_key", ""),
        severity=row["severity"],
        title=row["title"],
        body_template=payload.get("body_template", "{body}"),
        body_params=payload.get("body_params", {"body": row["body"]}),
        deeplink=payload.get("deeplink", ""),
        snapshot=payload.get("snapshot", {}),
        store_id=row["store_id"],
        alert_id=row["alert_id"],
        triggered_at=row["triggered_at"],
        push_id=row["push_id"],
        channels_succeeded=row["channels_succeeded"],
        last_error=row["last_error"],
    )


async def run_recovery_tick(now: datetime) -> None:
    """续推 crash-pending + failed。

    幂等/防双推分两层（PR166 P1）：

    1) 防双写 DB/audit —— update_status_optimistic 的原子按行认领
       （UPDATE ... WHERE push_status IN ('pending','failed') 命中 1 行才算认领，已 sent 不再命中）。
       而非靠行锁：本 fetch 跑在池连接的 autocommit 下、无外层事务，FOR UPDATE 的锁在 fetch()
       返回即释放、保护不了跨 push.send 网络 IO 的窗口；若强行用事务持锁又会把锁横跨网络 IO（更糟）。
    2) 防双推上游 U4 —— 认领在 push.send 之后，故两个续推方（多实例 / recovery 与 in-flight tick）
       可能各推一次同一行；这一层由 U4 侧的 alert_id 幂等键收口（payload['alert_id'] 对每行稳定不变，
       见 push.send），上游按 alert_id 去重，重复推送不产生重复通知。
       此处**刻意不引入 'sending' 中间态来在推送前认领**：那会让崩溃在推送中途的行卡在 'sending'
       永不被 recovery SELECT（WHERE push_status IN ('pending','failed')）重选，正好破坏 recovery
       存在的意义（续推 crash-pending）。两害相权，宁可依赖 alert_id 幂等承受一次幂等重推。

    U4 死信：failed 且 retry_count >= _MAX_RECOVERY_ATTEMPTS 的行不再被选中续推（终态/死信），
    仍以 failed 留表可被 oncall/看板查询。

    仅当 update_status_optimistic 认领成功（True）才写 audit —— 避免对已被他人发出的行双写 audit。
    """
    conn = await store_mod.get_conn()
    try:
        rows = await conn.fetch(
            "SELECT * FROM bot8p_alert_events "
            "WHERE (push_status='failed' AND retry_count < $1) "
            "   OR (push_status='pending' AND updated_at < now() - interval '60 seconds')",
            _MAX_RECOVERY_ATTEMPTS,
        )
        for row in rows:
            async with operator_scope(_bg_scope(row["store_id"])):
                ev = _row_to_event(row)
                result = await push.send(ev, client=None)
                updated = await store_mod.update_status_optimistic(conn, row, result)
                if updated:
                    ev = _replace_push_fields(ev, result)
                    await _audit_alert_push(conn, ev, f"recovery:{_new_tick_id(now)}", result.status)
    finally:
        await store_mod.release_conn(conn)  # 与 get_conn 配对释放，避免每 tick 泄一条池连接


def _replace_push_fields(ev: AlertEvent, result: Any) -> AlertEvent:
    """续推后把 push 结果回填进 AlertEvent 新副本（供 audit 读 push_id/channels/reason）。"""
    return replace(
        ev,
        push_id=result.push_id,
        channels_succeeded=result.channels_succeeded,
        last_error=result.reason,
    )
