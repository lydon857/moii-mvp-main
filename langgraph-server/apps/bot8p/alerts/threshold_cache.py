from __future__ import annotations

import json
import time
from typing import Any, cast

# 门#2 缓存 TTL：必须 ≥ threshold_refresh_tick 的刷新周期（main.py 注册为 3600s，jitter ±30s），
# 否则两次刷新之间存在「死窗口」——缓存过期但还没被下一次刷新重写，fresh_enabled 恒返回 False，
# alert_check_tick（每 300s）认为规则未启用，主动告警绝大多数时间根本不触发（PR166 P1）。
# 取 3900s（=刷新周期 3600 + 充裕余量），保证一条缓存项能存活到下一次刷新把它重写。
# 注：enabled 值唯一来源是这条按小时拉 U3 的刷新链路，比刷新周期更短的 TTL 不会提升对 U3 配置
# 变更的新鲜度（拉取节奏才是上限），只会制造死窗口；故 TTL 与刷新周期对齐才是正确选择。
_TTL_S = 3900.0
_cache: dict[tuple[str, str], tuple[float, bool]] = {}  # (store,rule) -> (ts, enabled)


def fresh_enabled(store_id: str, rule_type: str) -> bool:
    """门#2：刷新周期内新鲜度的 enabled 值。过期返回 False（保守，宁可漏不可误推）。"""
    hit = _cache.get((store_id, rule_type))
    if hit and (time.monotonic() - hit[0]) <= _TTL_S:
        return hit[1]
    return False


def put(store_id: str, rule_type: str, enabled: bool) -> None:
    _cache[(store_id, rule_type)] = (time.monotonic(), enabled)


def invalidate(store_id: str, rule_type: str) -> None:
    _cache.pop((store_id, rule_type), None)


async def refresh_all(conn: Any, stores: list[str]) -> None:
    """threshold_refresh_tick 每 1h：从 U3 拉 → upsert 本地 rules + 写门#2 缓存。
    U3 不可用 → 保留本地 bot8p_alert_rules 缓存（降级，PRD §6.1），吞错不动缓存。"""
    # 延迟 import 避免 L3 模块环：threshold_cache ←→ store ←→ engine
    from apps.bot8p.alerts import store as store_mod
    from apps.bot8p.upstream import threshold_client

    for store_id in stores:
        site_id = store_mod.to_site_id(store_id)
        try:
            resp = await threshold_client.get_thresholds(site_id)
        except Exception:
            continue                                  # 降级：保留本地缓存
        for t in resp["thresholds"]:
            rt = t["rule_type"]
            th = {k: v for k, v in t.items() if k not in ("rule_type", "enabled")}
            await store_mod.upsert_rule(conn, store_id, rt, t["enabled"], th)
            put(store_id, rt, t["enabled"])           # 门#2 缓存（TTL 覆盖整个刷新周期）


async def load(store_id: str) -> dict[str, Any]:
    """返回该店各 rule_type 的 threshold dict（读本地 bot8p_alert_rules 缓存）。"""
    # 延迟 import 避免 L3 模块环。
    from apps.bot8p.alerts import store as store_mod

    conn = await store_mod.get_conn()
    try:
        rows = await conn.fetch(
            "SELECT rule_type, threshold_json FROM bot8p_alert_rules WHERE store_id=$1", store_id
        )
        # asyncpg 本仓未注册 JSONB codec（见 tests/integration/test_db_integration.py 用 json.loads
        # 读回），threshold_json 取回是 str；不反序列化则规则全走默认值（静默忽略 U3 配置）。
        return {r["rule_type"]: _as_dict(r["threshold_json"]) for r in rows}
    finally:
        # 每店一次 acquire（嵌在 run_alert_tick 内），不 release 则单 tick 多店即耗尽 max_size=10。
        await store_mod.release_conn(conn)


def _as_dict(v: Any) -> dict[str, Any]:
    return cast("dict[str, Any]", json.loads(v) if isinstance(v, str) else v)
