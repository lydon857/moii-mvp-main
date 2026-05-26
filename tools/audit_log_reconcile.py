"""F7 双跑 reconcile —— v1.1 D4

设计要点（来自架构 v1.1 §3.2）：
- 双端共用 canonicalize() 函数，统一浮点 / None / key 顺序，禁止双方各自序列化产物相减
- request_id + sha256(canonicalize(params)) 双键比对
- 每小时 GitHub Actions cron 跑（不依赖 docker compose service，避免 service 自身故障静默）
- 首次不一致 → fail-closed（exit 1）+ stderr incident（webhook 投递留给 Task 5.4 启用双跑时）
- audit_log 写入前必须先经 sanitize_for_audit()（core/pii.py），responder 后置脱敏只针对回复文本

Plan revision B11 注：M1 阶段 fail-closed 仅 exit 1 + stderr 写 incident；24h cooldown / docker-compose
自动回滚降级为"webhook + 手动决策"，不在脚本里自动 docker compose down/up。
"""
from __future__ import annotations
import argparse
import asyncio
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

# 注意：asyncpg 在 fetch_audit_log() 内惰性 import —— 让纯函数 canonicalize()
# 不依赖 DB driver 即可单测（tests/tools/test_audit_log_reconcile.py）。

_REPO_ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = _REPO_ROOT / "docs" / "plans" / "current" / "F7_reconcile_reports"

# B11：双跑不一致冷却状态机文件（运行时态，不入 git）。
#
# ⚠️ M1 已知限制（接受，见任务拆解 §M1-F7 B11"降级为手动决策"）：
# 本脚本的 GitHub Actions 形态（audit-reconcile.yml）每小时在全新 ephemeral
# runner 上跑，_local/ 不跨运行保留 —— 故 CI 形态下 cooldown 不生效，每个不一致
# 小时都会重发 INCIDENT（fail-closed = exit 1 + stderr 仍成立，不会漏报）。
# cooldown 仅在「持久主机 / 挂持久卷」跑 reconcile 时才真正抑制重复告警；
# 此类部署可用 F7_COOLDOWN_FILE 指向持久路径。M1.1+ 若需 CI 内生效，再升级为
# Actions cache 或 DB 持久化（review C1）。
COOLDOWN_FLAG = Path(os.getenv("F7_COOLDOWN_FILE") or (_REPO_ROOT / "_local" / "F7_cooldown.flag"))
COOLDOWN_HOURS = 24

# B15：除 audit_log 逐行比对外，也按窗口比对这些表的行数；
# 双端行数不等 → 一边写丢了（即便 audit_log 恰好对得上）→ 触发 incident。
ROW_COUNT_TABLES: tuple[str, ...] = ("bot8p_messages", "bot8p_route_logs")


# 浮点 round 精度：消除 jsonb numeric ↔ Python float 表示差异（如 0.1+0.2）
_FLOAT_ROUND = 9


def _norm_number(v: float | Decimal) -> int | float:
    """归一数值：整值（含 1.0 / Decimal('1.0'）收敛为 int；非整值 round 到 9 位。

    解决 architect C3 关注点：同一逻辑值在 moii / bot8p 两库 jsonb 往返后
    可能读回 int / float / Decimal，必须产出同一 canonical 形态。
    """
    r = round(float(v), _FLOAT_ROUND)
    return int(r) if r == int(r) else r


def canonicalize(params: dict | None) -> str:
    """D4：双端共用归一函数。

    规则：
    - 数值（float / Decimal）：整值收敛为 int，非整值 round 到 9 位（_norm_number）
    - bool 原样保留（注意 isinstance(True, int) 为真，必须先于 int 判断）
    - None 字段：剔除（不参与 hash，避免 Python None 与 jsonb NULL 差异）
    - dict：key sort 排序
    - 输出 JSON：`ensure_ascii=False`（保留中文）+ 紧凑分隔符
    """

    def norm(v: Any) -> Any:
        if isinstance(v, bool):
            return v
        if isinstance(v, (float, Decimal)):
            return _norm_number(v)
        if isinstance(v, dict):
            return {k: norm(x) for k, x in sorted(v.items()) if x is not None}
        if isinstance(v, list):
            return [norm(x) for x in v]
        return v

    return json.dumps(norm(params or {}), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


# 比对纳入 hash 的完整 audit invariant —— review #139 P1.2 + codex round-2 收尾：
# 必须覆盖 (a) 跨店隔离漂移 store_id；(b) executed↔failed status；(c) operator/tool；
# (d) result 漂移（双端工具调用返回值不同 → 数据正确性问题）；(e) confirm_token 漂移
# （双端写确认 token 不一致 → user-visible 后果最严重的漂移）。
AUDIT_INVARIANT_FIELDS: tuple[str, ...] = (
    "operator_id", "store_id", "tool_name", "status",
    "params", "result", "confirm_token",
)


async def fetch_audit_log(dsn: str, window_start: datetime, window_end: datetime) -> list[dict]:
    """从 audit_log 表抽 [window_start, window_end) 区间的行"""
    import asyncpg  # 惰性 import：canonicalize 单测不需要 DB driver

    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            "SELECT request_id, operator_id, store_id, tool_name, status, "
            "params, result, confirm_token "
            "FROM bot8p_audit_log "
            "WHERE created_at >= $1 AND created_at < $2",
            window_start, window_end,
        )
        return [dict(r) for r in rows]
    finally:
        await conn.close()


async def fetch_row_counts(
    dsn: str, tables: tuple[str, ...], window_start: datetime, window_end: datetime
) -> dict[str, int]:
    """B15：按 [window_start, window_end) 窗口取各表行数。

    表不存在的库（如切库前 moii 库只有 bot8p_audit_log）用 to_regclass 探测后跳过，
    不让 'relation does not exist' 把整个 reconcile 炸成 exit 1。跳过的表不进结果，
    diff_row_counts 只比对两库都存在的表。
    """
    import asyncpg  # 惰性 import：纯函数单测不需要 DB driver

    conn = await asyncpg.connect(dsn)
    try:
        out: dict[str, int] = {}
        for table in tables:
            exists = await conn.fetchval("SELECT to_regclass($1)", table)
            if exists is None:
                continue
            out[table] = await conn.fetchval(
                f"SELECT count(*) FROM {table} "  # noqa: S608 — table 来自固定常量白名单
                "WHERE created_at >= $1 AND created_at < $2",
                window_start, window_end,
            )
        return out
    finally:
        await conn.close()


def diff_row_counts(
    moii_counts: dict[str, int], bot8p_counts: dict[str, int]
) -> dict:
    """B15：纯函数比对两库行数。只比对两库都报了数的表（交集）。

    某表仅一库存在（切库前 moii 缺 messages/route_logs）→ 不在交集 → 不误报；
    两库都有该表但行数不等 → 记入 mismatch，row_count_consistent=False。
    """
    common = set(moii_counts) & set(bot8p_counts)
    mismatch = {
        t: {"moii": moii_counts[t], "bot8p": bot8p_counts[t]}
        for t in sorted(common)
        if moii_counts[t] != bot8p_counts[t]
    }
    return {
        "row_count_moii": moii_counts,
        "row_count_bot8p": bot8p_counts,
        "row_count_mismatch": mismatch,
        "row_count_consistent": not mismatch,
    }


def _parse_jsonb(v: Any) -> Any:
    """asyncpg 在 jsonb 列上有时返回 dict、有时（PoolConnection without codec）返回
    str。统一解析成 Python 容器，让 canonicalize 看到同一形态。"""
    if isinstance(v, str):
        return json.loads(v) if v else {}
    return v


def _hash_row(row: dict) -> str:
    """对单条 audit row 的完整 invariant 算 canonical sha256。

    hash 输入是 AUDIT_INVARIANT_FIELDS 投影后的 canonical dict —— 跨 store_id /
    status / operator / tool / result / confirm_token 漂移都会让 hash 变。
    params / result 走 canonicalize（数值归一 / None 剔除 / sort_keys），
    confirm_token 是 text 直接入 hash。
    """
    projection = {
        "operator_id": row.get("operator_id"),
        "store_id": row.get("store_id"),
        "tool_name": row.get("tool_name"),
        "status": row.get("status"),
        "params": _parse_jsonb(row.get("params")),
        "result": _parse_jsonb(row.get("result")),
        "confirm_token": row.get("confirm_token"),
    }
    return hashlib.sha256(canonicalize(projection).encode("utf-8")).hexdigest()


def _index_rows(rows: list[dict]) -> dict[str, list[str]]:
    """按 request_id 分组该 request_id 下所有 tool 调用的 params hash。

    审计表语义是"一次 tool 调用一条" —— 同一个 /api/chat 的 request_id 下
    通常有多条 tool 调用。绝不能压成 {request_id: hash}（后写覆盖先写，
    只比最后一条，会漏报/误报双跑差异）。这里保留 request_id 下全部 hash 的
    multiset：用 sorted(list) 表达 —— 顺序无关，但条数 / 重复计数敏感。
    """
    idx: dict[str, list[str]] = {}
    for row in rows:
        idx.setdefault(row["request_id"], []).append(_hash_row(row))
    return {rid: sorted(hashes) for rid, hashes in idx.items()}


def _index_rows_by_field(rows: list[dict], field: str) -> dict[str, list[Any]]:
    """按 request_id 分组单字段取值（multiset） —— 供 drift 分类用。

    跟 _index_rows 的 hash multiset 不同，这里保留 canonical 形态便于 oncall 在
    incident 报告里直接 grep（hash 是不透明的，看不出"是 store_id 漂还是 status 漂"）。
    `result` / `params` 走 canonicalize：asyncpg 在 jsonb 上有时返回 dict 有时返回
    str，且同 dict 在不同 box 上 key 顺序不保证；不归一会出伪漂移。
    """
    def _norm(v: Any) -> Any:
        if field in ("result", "params"):
            return canonicalize(_parse_jsonb(v)) if v is not None else None
        return v

    idx: dict[str, list[Any]] = {}
    for row in rows:
        idx.setdefault(row["request_id"], []).append(_norm(row.get(field)))
    return {rid: sorted(vals, key=lambda x: ("" if x is None else str(x))) for rid, vals in idx.items()}


def classify_payload_diff(
    moii_rows: list[dict],
    bot8p_rows: list[dict],
    diff_request_ids: list[str],
) -> dict[str, list[str]]:
    """把 payload_diff 的 rid 按"哪个字段漂了"分桶 —— review #139 P1.2 + codex round-2。

    reviewer 强调跨店隔离漂移 / executed→failed / result 漂移 / confirm_token 漂移
    都是 reconcile 应抓的最贵 case；单纯报 payload_diff=[r1,r2,...] 对 oncall 不够
    —— 拿到 incident 仍要再去 DB 查每条 rid 看哪列变了。这里把分类前置：

    - `store_drift`        ：同 rid 下双端 store_id 多重集不同
    - `status_drift`       ：同 rid 下双端 status 多重集不同（executed/failed 漂移）
    - `operator_drift`     ：同 rid 下双端 operator_id 多重集不同
    - `tool_drift`         ：同 rid 下双端 tool_name 多重集不同
    - `result_drift`       ：同 rid 下双端 result 多重集不同（canonicalize 后比对）
    - `confirm_token_drift`：同 rid 下双端 confirm_token 多重集不同（写流程确认 token）
    - `params_only_drift`  ：以上 6 项都一致，仅 params 内容 hash 不同（业务逻辑漂移）

    一个 rid 可同时落入多桶（多字段同时漂）。
    """
    # M2 adds sched_prefix_drift on the existing FLAT dict;
    # M3 will later refactor the dict to {by_field, by_tool} and MUST preserve this sched handling.
    # Do not pre-refactor. (DEC-B)
    buckets: dict[str, list[str]] = {
        "store_drift": [],
        "status_drift": [],
        "operator_drift": [],
        "tool_drift": [],
        "result_drift": [],
        "confirm_token_drift": [],
        "params_only_drift": [],
        "sched_prefix_drift": [],
    }
    if not diff_request_ids:
        return buckets

    bucket_field = {
        "store_drift": "store_id",
        "status_drift": "status",
        "operator_drift": "operator_id",
        "tool_drift": "tool_name",
        "result_drift": "result",
        "confirm_token_drift": "confirm_token",
    }

    # 预算每字段 multiset 索引，避免 N×rid×field 重复扫描
    moii_by_field: dict[str, dict[str, list[Any]]] = {}
    bot8p_by_field: dict[str, dict[str, list[Any]]] = {}
    for field in bucket_field.values():
        moii_by_field[field] = _index_rows_by_field(moii_rows, field)
        bot8p_by_field[field] = _index_rows_by_field(bot8p_rows, field)

    for rid in diff_request_ids:
        # sched: 前缀 rid 来自后台调度器（告警引擎），路由到独立桶，
        # 不混入 user-facing 字段桶（避免 oncall 看 result_drift 等时含调度噪音）。
        if rid.startswith("sched:"):
            buckets["sched_prefix_drift"].append(rid)
            continue

        any_field_drift = False
        for bucket, field in bucket_field.items():
            moii_vals = moii_by_field[field].get(rid, [])
            bot8p_vals = bot8p_by_field[field].get(rid, [])
            if moii_vals != bot8p_vals:
                buckets[bucket].append(rid)
                any_field_drift = True
        if not any_field_drift:
            # 6 个 invariant 字段都一致 → 一定是 params 内容差
            buckets["params_only_drift"].append(rid)

    return {k: sorted(v) for k, v in buckets.items()}


def diff_audit_rows(moii_rows: list[dict], bot8p_rows: list[dict]) -> dict:
    """双端 audit row 比对 —— 纯函数（不碰 DB），便于单测覆盖重复 request_id。

    payload_diff：同一 request_id 在双端的 hash multiset 不相等 —— 既覆盖
    "params 内容不同"，也覆盖"同 request_id 下 tool 调用条数不同"。

    `drift_breakdown`：在 payload_diff 基础上把 rid 按漂移字段分桶（store /
    status / operator / tool / result / confirm_token / params_only），oncall 看
    incident 不再需要回 DB 猜哪个字段漂了。
    """
    moii_idx = _index_rows(moii_rows)
    bot8p_idx = _index_rows(bot8p_rows)

    missing_in_new = sorted(set(moii_idx) - set(bot8p_idx))
    missing_in_old = sorted(set(bot8p_idx) - set(moii_idx))
    payload_diff = sorted(
        rid
        for rid in (set(moii_idx) & set(bot8p_idx))
        if moii_idx[rid] != bot8p_idx[rid]
    )

    drift_breakdown = classify_payload_diff(moii_rows, bot8p_rows, payload_diff)

    return {
        "moii_count": len(moii_rows),
        "bot8p_count": len(bot8p_rows),
        "missing_in_new": missing_in_new,
        "missing_in_old": missing_in_old,
        "payload_diff": payload_diff,
        "drift_breakdown": drift_breakdown,
        "consistent": (
            len(moii_rows) == len(bot8p_rows)
            and not missing_in_new
            and not missing_in_old
            and not payload_diff
        ),
    }


async def reconcile_one_hour(
    moii_dsn: str,
    bot8p_dsn: str,
    window_start: datetime,
    window_end: datetime,
) -> dict:
    moii_rows = await fetch_audit_log(moii_dsn, window_start, window_end)
    bot8p_rows = await fetch_audit_log(bot8p_dsn, window_start, window_end)
    report = diff_audit_rows(moii_rows, bot8p_rows)

    # B15：叠加 messages / route_logs 行数比对
    moii_counts = await fetch_row_counts(moii_dsn, ROW_COUNT_TABLES, window_start, window_end)
    bot8p_counts = await fetch_row_counts(bot8p_dsn, ROW_COUNT_TABLES, window_start, window_end)
    rc = diff_row_counts(moii_counts, bot8p_counts)

    overall_consistent = report["consistent"] and rc["row_count_consistent"]
    return {
        "window": [window_start.isoformat(), window_end.isoformat()],
        **report,
        "audit_consistent": report["consistent"],   # audit_log 逐行比对（B15 前的口径）
        **rc,
        "consistent": overall_consistent,            # audit + 行数 综合判定
    }


def save_report(report: dict) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = (
        report["window"][0]
        .replace(":", "")
        .replace("+", "p")
    ) + ".json"
    path = REPORTS_DIR / safe_name
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


# ── B11：不一致冷却状态机（_local/F7_cooldown.flag）──────────────────────
#
# 双跑期 reconcile 若每小时都不一致，不应每小时都重复告警刷屏。第一次不一致
# 写 flag 并告警；24h 内的后续不一致只 exit 1（让 CI 红着），不重复 INCIDENT 投递；
# oncall 处理后跑 `--ack` 标记已确认，下次不一致重新视为新事件再次告警。


def _load_cooldown() -> dict | None:
    if not COOLDOWN_FLAG.exists():
        return None
    try:
        return json.loads(COOLDOWN_FLAG.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def cooldown_active(now: datetime, state: dict | None = None) -> bool:
    """flag 存在、未 ack、且距上次告警 < 24h → True（抑制重复告警）。"""
    state = state if state is not None else _load_cooldown()
    if not state or state.get("acked"):
        return False
    last = state.get("last_alert")
    if not last:
        return False
    try:
        last_dt = datetime.fromisoformat(last)
    except ValueError:
        return False
    return (now - last_dt) < timedelta(hours=COOLDOWN_HOURS)


def record_incident(now: datetime) -> None:
    """记录一次告警：复用同一未 ack 事件的 first_seen，刷新 last_alert。"""
    prev = _load_cooldown()
    first_seen = (
        prev.get("first_seen") if prev and not prev.get("acked") else None
    ) or now.isoformat()
    state = {"first_seen": first_seen, "last_alert": now.isoformat(), "acked": False}
    COOLDOWN_FLAG.parent.mkdir(parents=True, exist_ok=True)
    COOLDOWN_FLAG.write_text(json.dumps(state, indent=2), encoding="utf-8")


def ack_cooldown(now: datetime | None = None) -> bool:
    """oncall 一次性确认：把 flag 标记 acked，下次不一致重新告警。返回是否有 flag 可 ack。"""
    state = _load_cooldown()
    if not state:
        return False
    state["acked"] = True
    state["acked_at"] = (now or datetime.now(timezone.utc)).isoformat()
    COOLDOWN_FLAG.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return True


def _resolve_window(now: datetime, window: str) -> tuple[datetime, datetime]:
    """now 取整到小时；last-hour = [now-1h, now)"""
    now = now.replace(minute=0, second=0, microsecond=0)
    if window == "last-hour":
        return now - timedelta(hours=1), now
    raise ValueError(f"unknown window: {window!r}")


async def main(window: str) -> int:
    moii_dsn = os.environ.get("MOII_DB_URL")
    bot8p_dsn = os.environ.get("BOT8P_DB_URL")
    if not moii_dsn or not bot8p_dsn:
        # RECONCILE_REQUIRED=true（双跑启用后由运维置位）时，缺 DSN 不再静默
        # exit 0 —— 防止 secret 配置漏了导致 reconcile 永远"成功"却根本没跑。
        required = os.environ.get("RECONCILE_REQUIRED", "").strip().lower() in (
            "1", "true", "yes",
        )
        msg = "[reconcile] MOII_DB_URL / BOT8P_DB_URL not configured"
        if required:
            print(f"{msg} — RECONCILE_REQUIRED=true → fail-closed (exit 1)", file=sys.stderr)
            return 1
        print(f"{msg} — expected before F7 double-run starts; exit 0", file=sys.stderr)
        return 0

    start, end = _resolve_window(datetime.now(timezone.utc), window)
    report = await reconcile_one_hour(moii_dsn, bot8p_dsn, start, end)
    path = save_report(report)
    print(f"[reconcile] window={start.isoformat()} consistent={report['consistent']} report={path}")

    if not report["consistent"]:
        # B11：24h 内已就同一事件告警过 → 仍 exit 1（CI 红），但不重复 INCIDENT 投递。
        now = datetime.now(timezone.utc)
        if cooldown_active(now):
            print(
                "[reconcile] inconsistent but within 24h cooldown — 告警已抑制"
                "（oncall 处理后跑 `--ack` 重置）",
                file=sys.stderr,
            )
            return 1
        webhook = os.environ.get("INCIDENT_WEBHOOK")
        print(
            f"[INCIDENT] reconcile inconsistent (webhook={'set' if webhook else 'unset'}): "
            f"{json.dumps(report)[:500]}",
            file=sys.stderr,
        )
        record_incident(now)
        return 1
    return 0


def _cli() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", default="last-hour")
    ap.add_argument(
        "--ack",
        action="store_true",
        help="B11：oncall 确认已处理本轮双跑不一致，重置冷却（下次不一致重新告警）",
    )
    args = ap.parse_args()
    if args.ack:
        ok = ack_cooldown()
        print(
            "[reconcile] cooldown flag 已 ack" if ok else "[reconcile] 无 cooldown flag 可 ack"
        )
        return 0
    return asyncio.run(main(args.window))


if __name__ == "__main__":
    sys.exit(_cli())
