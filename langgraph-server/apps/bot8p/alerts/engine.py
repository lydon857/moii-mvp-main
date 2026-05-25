"""主动告警 tick 编排（L2 编排层）。

C8（DEC-A）：背景告警链路经共享 operator_scope 设单店 system scope，逐店【串行】处理，
禁 asyncio.gather 跨店（N3 —— 防 ctxvar 跨店串台）。本文件只做编排：取店→设 scope→
评估规则→dedup→落 pending；数据访问在 store.py，业务在 dedup/threshold_cache/storm。

M2-T1 仅 device_offline；M2-T2 追加 revenue_drop / occupancy_anomaly + threshold 热加载。
DB pipeline 全路径在 M2-T3 测试（threshold_cache.load 读本地 rules 缓存，依赖 store.get_conn）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from apps.bot8p.alerts import dedup
from apps.bot8p.alerts import snapshot as snap_mod
from apps.bot8p.alerts import storm
from apps.bot8p.alerts import store as store_mod
from apps.bot8p.alerts import threshold_cache
from apps.bot8p.alerts.rules.base import Rule, RuleError
from apps.bot8p.alerts.rules.device_offline import DeviceOfflineRule
from apps.bot8p.alerts.rules.occupancy_anomaly import OccupancyAnomalyRule
from apps.bot8p.alerts.rules.revenue_drop import RevenueDropRule
from apps.bot8p.auth_operator import OperatorScope
from apps.bot8p.scope import operator_scope

# 3 类规则纯函数；load_snapshot 按 enabled 集按需拉对应上游（U1/U2-h）。
_RULES: list[Rule] = [DeviceOfflineRule(), RevenueDropRule(), OccupancyAnomalyRule()]


def _new_tick_id(now: datetime) -> str:
    # sched: 前缀供 reconcile 区分调度来源（与 audit 链路对账）
    return f"sched:alert:{now.strftime('%Y%m%dT%H%M%S')}"


def _bg_scope(store_id: str) -> OperatorScope:
    return OperatorScope(operator_id="system:alert", store_ids=(store_id,), role="system")


async def run_alert_tick(now: datetime) -> None:
    tick_id = _new_tick_id(now)
    conn = await store_mod.get_conn()
    for store_id in await store_mod.list_opt_in_stores(conn):       # 门#1
        # C8 强制串行；禁 asyncio.gather 跨店（N3）。共享 async ctxmgr（DEC-A）。
        async with operator_scope(_bg_scope(store_id)):
            try:
                await _process_store(conn, store_id, tick_id, now)
            except snap_mod.UpstreamError:
                store_mod.metric_inc("bot8p_upstream_error_total", store_id)
                continue                                            # 失败隔离，不写 audit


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
    pending = storm.aggregate_if_storm(pending, store_id)            # M2-T3 实装，T1 直通
    for cand in pending:
        ev = store_mod.assign_alert_id(cand, now)                    # candidate → AlertEvent
        await store_mod.persist_pending(conn, ev, tick_id)
