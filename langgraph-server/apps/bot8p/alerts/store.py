"""bot8p M2 / 主动告警数据访问层（bot8p 库内 3 张表）。

只放数据访问 —— 业务逻辑（dedup / threshold / push）在各自模块。
本文件 check_schema() 为完整实现（启动门）；其余签名锁定，
record/update_status/assign_alert_id 等完整实现落后续步骤（Step 20/41/45）。

base.AlertCandidate / AlertEvent 由 Task C 创建，这里用 TYPE_CHECKING +
字符串注解延迟引用，避免运行期 import 未就绪模块（DEC：option b）。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

from apps.bot8p.alerts.dedup import dedup_key_hash
from apps.bot8p.alerts.rules.base import AlertEvent, safe_format
from core.pii import sanitize_for_audit  # 测试 monkeypatch 此路径，故模块级 import

if TYPE_CHECKING:  # pragma: no cover - 仅类型检查期引用，运行期不导入
    from apps.bot8p.alerts.rules.base import AlertCandidate


_REQUIRED_TABLES = ("bot8p_alert_rules", "bot8p_alert_events", "bot8p_store_credentials")


async def check_schema(conn: Any) -> None:
    """启动门：3 表缺任一则抛 RuntimeError（拒启动 / exit 1）。"""
    rows = await conn.fetch(
        "SELECT tablename FROM pg_tables "
        "WHERE schemaname = 'public' AND tablename = ANY($1::text[])",
        list(_REQUIRED_TABLES),
    )
    present = {r["tablename"] for r in rows}
    missing = [t for t in _REQUIRED_TABLES if t not in present]
    if missing:
        raise RuntimeError(f"missing table(s): {missing}")  # 启动拒启动（exit 1）


# ── 数据访问签名（锁定；完整实现落后续步骤）──────────────────────


async def get_conn() -> Any:  # 从 M1 共享池 acquire 一条连接（单测用 monkeypatch 注入 fake conn）
    # acquire 出的连接必须由调用方 release（见 engine.run_alert_tick/run_recovery_tick 与
    # threshold_cache.load 的 try/finally）；否则每 tick / 每店各泄一条，max_size=10 很快耗尽。
    from core.db_pool import get_pool

    pool = await get_pool()
    return await pool.acquire()


async def release_conn(conn: Any) -> None:  # 与 get_conn 配对释放（单测注入的 fake conn 无 release，吞掉）
    if conn is None:
        return
    from core.db_pool import get_pool

    try:
        pool = await get_pool()
        await pool.release(conn)
    except Exception:
        # 释放失败不应炸 tick（如单测 fake conn / 已关闭池）；连接最终由池回收/超时清理。
        return


def to_site_id(store_id: str) -> str:  # store_id → 上游 site_id（M2 mock 期恒等）
    return store_id


def in_business_hours(store_id: str, now: datetime) -> bool:  # 营业时段判定
    # M2 mock 期恒真（与 to_site_id 同期 mock）；真实时段表查询落 M2-T2。
    return True


def metric_inc(name: str, label: str) -> None:  # 计数器自增；不抛、不阻塞 tick
    # M2-T1：no-op skeleton（绝不抛、绝不阻塞 tick）。真实 Prometheus 计数器落后续步骤。
    return None


def assign_alert_id(cand: "AlertCandidate", now: datetime) -> "AlertEvent":  # candidate → AlertEvent
    """candidate → AlertEvent：补 store_id（dedup_key 前缀）/alert_id/triggered_at。

    store_id 取 dedup_key 前缀（格式 {store_id}:{rule_type}:...）；alert_id 唯一
    （uuid 短后缀，单 tick 内多条候选不撞 UNIQUE(alert_id)）。
    """
    seq = uuid.uuid4().hex[:8]
    return AlertEvent(
        rule_type=cand.rule_type,
        dedup_key=cand.dedup_key,
        severity=cand.severity,
        title=cand.title,
        body_template=cand.body_template,
        body_params=cand.body_params,
        deeplink=cand.deeplink,
        snapshot=cand.snapshot,
        store_id=cand.dedup_key.split(":")[0],
        alert_id=f"alt_{now.strftime('%Y%m%d')}_{seq}",
        triggered_at=now,
    )


def _sanitize_text(text: str) -> str:
    """脱敏单条文本（last_error / reason）。经 sanitize_for_audit 走 PII 掩码后取回标量值；
    返回值不为 str 时回退原文（兼容测试 monkeypatch 的桩返回）。"""
    out = sanitize_for_audit({"v": text})
    val = out.get("v") if isinstance(out, dict) else None
    return val if isinstance(val, str) else text


def _payload_of(ev: "AlertEvent") -> dict[str, Any]:
    """事件持久化 payload（落地页防撕裂用的触发时刻快照 + 文案参数）。"""
    return {
        "dedup_key": ev.dedup_key,
        "deeplink": ev.deeplink,
        "body_template": ev.body_template,
        "body_params": ev.body_params,
        "snapshot": ev.snapshot,
    }


async def persist_pending(conn: Any, ev: "AlertEvent", tick_id: str) -> None:
    """① 写 pending 行；payload_json / last_error 写前过 sanitize_for_audit()。"""
    payload_json = sanitize_for_audit(_payload_of(ev))
    last_error = _sanitize_text(ev.last_error) if ev.last_error is not None else None
    body, _ = safe_format(ev.body_template, ev.body_params)  # P2.2：渲染失败落占位，行仍落 pending 可恢复
    await conn.execute(
        "INSERT INTO bot8p_alert_events "
        "(alert_id, store_id, rule_type, dedup_key_hash, severity, title, body, "
        " triggered_at, push_status, last_error, payload_json) "
        "VALUES ($1,$2,$3,$4,$5,$6,$7,COALESCE($8, NOW()),'pending',$9,$10::jsonb)",
        ev.alert_id, ev.store_id, ev.rule_type, dedup_key_hash(ev.dedup_key),
        ev.severity, ev.title, body, ev.triggered_at, last_error,
        json.dumps(payload_json, ensure_ascii=False, default=str),
    )


async def record(conn: Any, cand: "AlertCandidate", tick_id: str, status: str) -> None:
    """落非推送态行（deduped / skipped / aggregated）—— 不写 audit（N6）。"""
    payload_json = sanitize_for_audit(
        {
            "dedup_key": cand.dedup_key,
            "deeplink": cand.deeplink,
            "snapshot": cand.snapshot,
        }
    )
    body, _ = safe_format(cand.body_template, cand.body_params)  # P2.2：渲染失败落占位不炸 tick
    await conn.execute(
        "INSERT INTO bot8p_alert_events "
        "(alert_id, store_id, rule_type, dedup_key_hash, severity, title, body, "
        " triggered_at, push_status, payload_json) "
        "VALUES ($1,$2,$3,$4,$5,$6,$7,NOW(),$8,$9::jsonb)",
        f"alt_{status}_{uuid.uuid4().hex[:12]}",
        cand.dedup_key.split(":")[0], cand.rule_type, dedup_key_hash(cand.dedup_key),
        cand.severity, cand.title, body, status,
        json.dumps(payload_json, ensure_ascii=False, default=str),
    )


async def update_status(conn: Any, ev: "AlertEvent", result: Any) -> "AlertEvent":
    """③ 按 alert_id 回填推送态；返回填好 push 字段的新 AlertEvent 副本（流水线传给 audit）。"""
    last_error = _sanitize_text(result.reason) if result.reason is not None else None
    await conn.execute(
        "UPDATE bot8p_alert_events SET "
        "push_status=$1, push_id=$2, channels_succeeded=$3::jsonb, "
        "pushed_at=NOW(), last_error=$4, updated_at=NOW() "
        "WHERE alert_id=$5",
        result.status, result.push_id,
        json.dumps(result.channels_succeeded, ensure_ascii=False, default=str),
        last_error, ev.alert_id,
    )
    return replace(
        ev,
        push_id=result.push_id,
        channels_succeeded=result.channels_succeeded,
        last_error=result.reason,
    )


async def update_status_optimistic(conn: Any, row: Any, result: Any) -> bool:
    """乐观续推回填：仅当行仍在 ('pending','failed') 时才认领并更新（避免 recovery
    与 in-flight tick 双推已 sent 行）。返回 True 表示本 worker 真正认领了该行；
    False 表示已被他人发出（sent）—— recovery 不再轰炸。

    last_error 与 update_status 同路过 _sanitize_text；JSONB 走 json.dumps + ::jsonb。
    """
    last_error = _sanitize_text(result.reason) if result.reason is not None else None
    status_tag = await conn.execute(
        "UPDATE bot8p_alert_events SET "
        "push_status=$1, push_id=$2, channels_succeeded=$3::jsonb, "
        "pushed_at=NOW(), last_error=$4, retry_count=retry_count+1, updated_at=NOW() "
        "WHERE alert_id=$5 AND push_status IN ('pending','failed')",
        result.status, result.push_id,
        json.dumps(result.channels_succeeded, ensure_ascii=False, default=str),
        last_error, row["alert_id"],
    )
    return _affected_rows(status_tag) > 0


def _affected_rows(status_tag: Any) -> int:
    """解析 asyncpg execute 的命令完成标记（如 'UPDATE 1'）→ 受影响行数。"""
    if not isinstance(status_tag, str):
        return 0
    parts = status_tag.split()
    if len(parts) >= 2 and parts[-1].isdigit():
        return int(parts[-1])
    return 0


async def list_opt_in_stores(conn: Any) -> list[str]:  # 门#1
    rows = await conn.fetch(
        "SELECT DISTINCT store_id FROM bot8p_alert_rules WHERE enabled = TRUE"
    )
    return [r["store_id"] for r in rows]


async def upsert_rule(
    conn: Any, store_id: str, rule_type: str, enabled: bool, threshold_json: dict[str, Any]
) -> None:
    # threshold 热加载 upsert（ON CONFLICT(store_id,rule_type)）。JSONB 经 $n::jsonb + json.dumps
    # 序列化，与 audit.py 写法一致。
    await conn.execute(
        "INSERT INTO bot8p_alert_rules (store_id, rule_type, enabled, threshold_json, updated_at) "
        "VALUES ($1, $2, $3, $4::jsonb, NOW()) "
        "ON CONFLICT (store_id, rule_type) DO UPDATE SET "
        "enabled = EXCLUDED.enabled, threshold_json = EXCLUDED.threshold_json, updated_at = NOW()",
        store_id,
        rule_type,
        enabled,
        json.dumps(threshold_json, ensure_ascii=False, default=str),
    )


async def list_recent_alerts(
    conn: Any,
    store_ids: list[str],
    since: datetime | None,
    limit: int,
) -> list[dict[str, Any]]:
    """GET /api/alerts 的只读查询：按 store 范围拉最近告警，倒序，含 deeplink 抽取。

    - 只返回 push_status ∈ (pending,sent,failed)，排除 deduped/skipped/aggregated 子事件噪声。
    - store_ids 是唯一 store 过滤源（端点层已据 scope 收口，见 main.py）。
    - 命中索引 idx_alert_events_store_time (store_id, triggered_at DESC)。
    """
    rows = await conn.fetch(
        """
        SELECT alert_id, store_id, rule_type, severity, title, body, triggered_at,
               push_status, payload_json->>'deeplink' AS deeplink
        FROM bot8p_alert_events
        WHERE store_id = ANY($1)
          AND push_status IN ('pending','sent','failed')
          AND ($2::timestamptz IS NULL OR triggered_at > $2)
        ORDER BY triggered_at DESC
        LIMIT $3
        """,
        store_ids, since, limit,
    )
    return [dict(r) for r in rows]
