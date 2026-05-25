"""bot8p M2 / 主动告警数据访问层（bot8p 库内 3 张表）。

只放数据访问 —— 业务逻辑（dedup / threshold / push）在各自模块。
本文件 check_schema() 为完整实现（启动门）；其余签名锁定，
record/update_status/assign_alert_id 等完整实现落后续步骤（Step 20/41/45）。

base.AlertCandidate / AlertEvent 由 Task C 创建，这里用 TYPE_CHECKING +
字符串注解延迟引用，避免运行期 import 未就绪模块（DEC：option b）。
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - 仅类型检查期引用，运行期不导入
    # rules/base.py 已由 Task C 落地（M2-T1.D 起 import-not-found ignore 已无意义，去之）
    from apps.bot8p.alerts.rules.base import (
        AlertCandidate,
        AlertEvent,
    )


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


async def get_conn() -> Any:  # 返回 bot8p 库连接（复用 M1 pool；单测用 mock_get_pool 注入）
    raise NotImplementedError


def to_site_id(store_id: str) -> str:  # store_id → 上游 site_id（M2 mock 期恒等）
    return store_id


def in_business_hours(store_id: str, now: datetime) -> bool:  # 营业时段判定
    # M2 mock 期恒真（与 to_site_id 同期 mock）；真实时段表查询落 M2-T2。
    return True


def metric_inc(name: str, label: str) -> None:  # 计数器自增；不抛、不阻塞 tick
    # M2-T1：no-op skeleton（绝不抛、绝不阻塞 tick）。真实 Prometheus 计数器落后续步骤。
    return None


def assign_alert_id(cand: "AlertCandidate", now: datetime) -> "AlertEvent":  # candidate → AlertEvent
    raise NotImplementedError


async def persist_pending(conn: Any, ev: "AlertEvent", tick_id: str) -> None:
    # ① 写 pending 行；payload_json/last_error 过 sanitize_for_audit()
    raise NotImplementedError


async def record(conn: Any, cand: "AlertCandidate", tick_id: str, status: str) -> None:
    # 落非推送态行
    raise NotImplementedError


async def update_status(conn: Any, ev: "AlertEvent", result: Any) -> None:
    raise NotImplementedError


async def update_status_optimistic(conn: Any, row: Any, result: Any) -> bool:
    raise NotImplementedError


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
