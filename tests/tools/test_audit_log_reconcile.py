"""tools/audit_log_reconcile.py canonicalize 函数回归测试（v1.1 D4）

为何重要：reconcile 的 fail-closed 触发条件 = 双端 sha256(canonicalize(params)) 不等。
canonicalize 双端用同一份代码，必须对常见 dict 形态完全确定性输出，否则会误触发 M1.1 降级。
"""
from __future__ import annotations
import sys
from decimal import Decimal
from pathlib import Path

import pytest

# 让测试不依赖项目根 conftest，直接从 tools/ 取
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tools.audit_log_reconcile import (  # noqa: E402
    canonicalize,
    classify_payload_diff,
    diff_audit_rows,
    diff_row_counts,
    cooldown_active,
    record_incident,
    ack_cooldown,
)
import tools.audit_log_reconcile as reconcile_mod  # noqa: E402


def test_canonicalize_empty_dict():
    assert canonicalize({}) == "{}"
    assert canonicalize(None) == "{}"


def test_canonicalize_sort_keys():
    a = canonicalize({"b": 1, "a": 2})
    b = canonicalize({"a": 2, "b": 1})
    assert a == b == '{"a":2,"b":1}'


def test_canonicalize_drops_none_recursively():
    """None 字段被剔除，避免 Python None vs jsonb NULL 差异"""
    assert canonicalize({"a": 1, "b": None}) == '{"a":1}'
    assert canonicalize({"a": {"x": None, "y": 1}}) == '{"a":{"y":1}}'


def test_canonicalize_float_norm():
    """同值不同表示（1.0 vs 1）必须出同一 hash 输入"""
    assert canonicalize({"v": 1.0}) == canonicalize({"v": 1})
    # 浮点精度边界：`f"{x:.10g}"` 把 0.1+0.2 归一到稳定字符串
    a = canonicalize({"v": 0.1 + 0.2})
    b = canonicalize({"v": 0.3})
    assert a == b, f"floating norm broken: {a!r} != {b!r}"


def test_canonicalize_decimal():
    assert canonicalize({"v": Decimal("1.5")}) == canonicalize({"v": 1.5})


def test_canonicalize_unicode_no_escape():
    """ensure_ascii=False — 中文/emoji 保留原样，方便 grep + 体积更小"""
    out = canonicalize({"k": "中文测试"})
    assert "中文" in out
    assert "\\u" not in out


def test_canonicalize_nested_list():
    assert canonicalize({"items": [{"b": 1, "a": 2}, {"c": 3}]}) == \
        '{"items":[{"a":2,"b":1},{"c":3}]}'


def test_canonicalize_compact_separators():
    """sha256 输入要稳定 — separator 是逗号无空格"""
    assert ", " not in canonicalize({"a": 1, "b": 2})
    assert ": " not in canonicalize({"a": 1})


# ── diff_audit_rows：重复 request_id 比对（P1.3 review fix）──────────────
#
# 审计表"一次 tool 调用一条"，同一 /api/chat 的 request_id 下可有多条 tool 调用。
# 旧实现把 rows 压成 {request_id: hash}，后写覆盖先写、只比最后一条 —— 会漏报。
# diff_audit_rows 改用按 request_id 分组的 hash multiset 比对，下面覆盖这些场景。


def _row(rid: str, **params) -> dict:
    """构造一条 audit row（仅含 diff_audit_rows 用到的 request_id / params）。"""
    return {"request_id": rid, "params": params}


def _full_row(rid: str, *, operator_id="op1", store_id="s1", tool_name="t1",
              status="executed", result=None, confirm_token=None, **params) -> dict:
    """构造完整 invariant audit row（review #139 P1.2 + codex round-2 新比对项目）。

    `result` / `confirm_token` 默认 None：让旧用例（仅断言 store/status/operator/tool/
    params 漂移）继续成立 —— 两侧都 None → canonicalize 剔除 → 不影响 hash。
    """
    return {
        "request_id": rid,
        "operator_id": operator_id,
        "store_id": store_id,
        "tool_name": tool_name,
        "status": status,
        "params": params,
        "result": result,
        "confirm_token": confirm_token,
    }


def test_diff_identical_is_consistent():
    rows = [_row("r1", a=1), _row("r2", b=2)]
    out = diff_audit_rows(rows, list(rows))
    assert out["consistent"] is True
    assert out["payload_diff"] == []


def test_diff_duplicate_request_id_order_independent():
    """同一 request_id 下多条 tool 调用 —— multiset 语义，行顺序不影响判定。"""
    moii = [_row("r1", a=1), _row("r1", a=2)]
    bot8p = [_row("r1", a=2), _row("r1", a=1)]   # 同 multiset，顺序相反
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is True
    assert out["payload_diff"] == []


def test_diff_duplicate_request_id_count_mismatch():
    """同 request_id 在双端条数不同 —— 必须报 payload_diff、判不一致。"""
    moii = [_row("r1", a=1), _row("r1", a=1)]    # r1 两条
    bot8p = [_row("r1", a=1)]                    # r1 仅一条
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is False
    assert out["payload_diff"] == ["r1"]


def test_diff_duplicate_request_id_masked_diff_is_caught():
    """关键回归：同 request_id 下"最后一条"双端相同、但更早一条不同。

    旧实现 {request_id: hash} 后写覆盖先写，只剩最后一条参与比对，会把这种差异
    误判为一致（false negative）。multiset 比对必须抓到。
    """
    moii = [_row("r1", x=1), _row("r1", x=2)]     # 末条 x=2
    bot8p = [_row("r1", x=999), _row("r1", x=2)]  # 末条同为 x=2，首条 x=999 不同
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is False
    assert out["payload_diff"] == ["r1"]


def test_diff_missing_request_id():
    moii = [_row("r1", a=1), _row("r2", a=2)]
    bot8p = [_row("r1", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["missing_in_new"] == ["r2"]   # moii 有、bot8p 无
    assert out["missing_in_old"] == []
    assert out["consistent"] is False


# ── 完整 invariant hash（review #139 P1.2 fix）────────────────────────
#
# 旧 _hash_row 只 hash params，跨店 / 状态 / operator / tool 漂移都漏。
# 新实现把 (operator_id, store_id, tool_name, status, params) 全纳入 hash。


def test_diff_cross_store_drift_caught():
    """跨店隔离漂移：同 request_id + params + tool，但 store_id 不同 → 必须报。

    这是 reconcile 应抓的最贵 case 之一 —— 双端把同一单据写到了不同 store_id。
    """
    moii = [_full_row("r1", store_id="A", a=1)]
    bot8p = [_full_row("r1", store_id="B", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is False
    assert out["payload_diff"] == ["r1"]


def test_diff_status_drift_caught():
    """执行状态漂移：moii executed / bot8p failed → 必须报。"""
    moii = [_full_row("r1", status="executed", a=1)]
    bot8p = [_full_row("r1", status="failed", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is False
    assert out["payload_diff"] == ["r1"]


def test_diff_operator_drift_caught():
    """operator 漂移：双端把同 request_id 归到不同操作员 → 必须报。"""
    moii = [_full_row("r1", operator_id="op_A", a=1)]
    bot8p = [_full_row("r1", operator_id="op_B", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is False
    assert out["payload_diff"] == ["r1"]


def test_diff_tool_name_drift_caught():
    """tool 漂移：双端同 request_id 调了不同的 tool → 必须报。"""
    moii = [_full_row("r1", tool_name="manager.shift", a=1)]
    bot8p = [_full_row("r1", tool_name="manager.report", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is False
    assert out["payload_diff"] == ["r1"]


def test_diff_result_drift_caught():
    """result 漂移：双端工具返回值不同 → 数据正确性漂移，必须报。

    codex round-2：reverse-training / 双跑校对的高价值信号 —— 上游消费端拿到
    不一致数据。reviewer 反例：旧侧 success=True/data={revenue:500}，新侧
    success=False/data={revenue:0}，request_id+params 一样但语义已变。
    """
    moii = [_full_row("r1", result={"success": True, "data": {"revenue": 500}}, a=1)]
    bot8p = [_full_row("r1", result={"success": False, "data": {"revenue": 0}}, a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is False
    assert out["payload_diff"] == ["r1"]


def test_diff_result_canonical_dict_order_no_false_drift():
    """dict key 顺序不同但语义等价 → 不能误报 result 漂移。

    asyncpg jsonb 解码在不同 box 上 key 顺序不保证；canonicalize 走 sort_keys
    保证同义 dict 出同 hash。
    """
    moii = [_full_row("r1", result={"b": 2, "a": 1})]
    bot8p = [_full_row("r1", result={"a": 1, "b": 2})]   # 同 dict，key 顺序相反
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is True
    assert out["payload_diff"] == []


def test_diff_confirm_token_drift_caught():
    """confirm_token 漂移：双端写流程确认 token 不一致 → user-visible 后果最严重。

    codex round-2：旧侧拿到用户确认 token 成功执行，新侧没拿到确认却插了同一条
    —— 业务后果是双倍执行 / 假确认。这是 reconcile 必抓的场景。
    """
    moii = [_full_row("r1", confirm_token="tok_abc", status="executed", a=1)]
    bot8p = [_full_row("r1", confirm_token="tok_xyz", status="executed", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is False
    assert out["payload_diff"] == ["r1"]


def test_diff_confirm_token_null_vs_set_caught():
    """一侧无 confirm_token、一侧有 → 必须报（写确认流程一边走了一边没走）。"""
    moii = [_full_row("r1", confirm_token=None, a=1)]
    bot8p = [_full_row("r1", confirm_token="tok_xyz", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is False
    assert out["payload_diff"] == ["r1"]


def test_diff_full_invariant_match_is_consistent():
    """完整 invariant 全一致 → consistent。"""
    moii = [_full_row("r1", operator_id="op1", store_id="s1",
                       tool_name="t1", status="executed", a=1)]
    bot8p = [_full_row("r1", operator_id="op1", store_id="s1",
                        tool_name="t1", status="executed", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["consistent"] is True


# ── drift_breakdown 分类（review #139 P1.2 收尾，便于 oncall）─────────────


def test_drift_breakdown_store_only():
    """单 store_id 漂移 → 只落 store_drift 桶，其他桶空。"""
    moii = [_full_row("r1", store_id="A", a=1)]
    bot8p = [_full_row("r1", store_id="B", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["drift_breakdown"]["store_drift"] == ["r1"]
    assert out["drift_breakdown"]["status_drift"] == []
    assert out["drift_breakdown"]["operator_drift"] == []
    assert out["drift_breakdown"]["tool_drift"] == []
    assert out["drift_breakdown"]["params_only_drift"] == []


def test_drift_breakdown_status_only():
    moii = [_full_row("r1", status="executed", a=1)]
    bot8p = [_full_row("r1", status="failed", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["drift_breakdown"]["status_drift"] == ["r1"]
    assert out["drift_breakdown"]["store_drift"] == []
    assert out["drift_breakdown"]["params_only_drift"] == []


def test_drift_breakdown_operator_only():
    moii = [_full_row("r1", operator_id="op_A", a=1)]
    bot8p = [_full_row("r1", operator_id="op_B", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["drift_breakdown"]["operator_drift"] == ["r1"]


def test_drift_breakdown_tool_only():
    moii = [_full_row("r1", tool_name="manager.shift", a=1)]
    bot8p = [_full_row("r1", tool_name="manager.report", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert out["drift_breakdown"]["tool_drift"] == ["r1"]


def test_drift_breakdown_params_only_drift():
    """4 个 invariant 字段全等，仅 params hash 不同 → 落 params_only_drift。"""
    moii = [_full_row("r1", operator_id="op1", store_id="s1",
                       tool_name="t1", status="executed", a=1)]
    bot8p = [_full_row("r1", operator_id="op1", store_id="s1",
                        tool_name="t1", status="executed", a=2)]
    out = diff_audit_rows(moii, bot8p)
    assert out["drift_breakdown"]["params_only_drift"] == ["r1"]
    assert out["drift_breakdown"]["store_drift"] == []
    assert out["drift_breakdown"]["status_drift"] == []


def test_drift_breakdown_result_only():
    """单 result 漂移 → 只落 result_drift 桶。"""
    moii = [_full_row("r1", result={"success": True, "n": 1})]
    bot8p = [_full_row("r1", result={"success": False, "n": 0})]
    out = diff_audit_rows(moii, bot8p)
    assert out["drift_breakdown"]["result_drift"] == ["r1"]
    assert out["drift_breakdown"]["confirm_token_drift"] == []
    assert out["drift_breakdown"]["store_drift"] == []
    assert out["drift_breakdown"]["params_only_drift"] == []


def test_drift_breakdown_confirm_token_only():
    """单 confirm_token 漂移 → 只落 confirm_token_drift 桶。"""
    moii = [_full_row("r1", confirm_token="tok_old")]
    bot8p = [_full_row("r1", confirm_token="tok_new")]
    out = diff_audit_rows(moii, bot8p)
    assert out["drift_breakdown"]["confirm_token_drift"] == ["r1"]
    assert out["drift_breakdown"]["result_drift"] == []
    assert out["drift_breakdown"]["store_drift"] == []
    assert out["drift_breakdown"]["params_only_drift"] == []


def test_drift_breakdown_multi_field_drift():
    """同 rid 多字段同时漂 → 同时落多桶（不是互斥分类）。

    codex round-2 强调 result + confirm_token 加入分类后，多字段组合 case
    应落对应所有桶；params_only_drift 只在 6 个 invariant 字段全等时才落。
    """
    moii = [_full_row("r1", store_id="A", status="executed",
                       result={"ok": True}, confirm_token="tok_old", a=1)]
    bot8p = [_full_row("r1", store_id="B", status="failed",
                        result={"ok": False}, confirm_token="tok_new", a=1)]
    out = diff_audit_rows(moii, bot8p)
    assert "r1" in out["drift_breakdown"]["store_drift"]
    assert "r1" in out["drift_breakdown"]["status_drift"]
    assert "r1" in out["drift_breakdown"]["result_drift"]
    assert "r1" in out["drift_breakdown"]["confirm_token_drift"]
    # 既然 4 个字段都漂了，不再落 params_only
    assert out["drift_breakdown"]["params_only_drift"] == []


def test_drift_breakdown_empty_when_consistent():
    """无差异时 drift_breakdown 全空、不抛。"""
    moii = [_full_row("r1", a=1), _full_row("r2", b=2)]
    out = diff_audit_rows(moii, list(moii))
    assert out["consistent"] is True
    for bucket in ("store_drift", "status_drift", "operator_drift",
                   "tool_drift", "result_drift", "confirm_token_drift",
                   "params_only_drift", "sched_prefix_drift"):
        assert out["drift_breakdown"][bucket] == []


# ── B15：messages / route_logs 行数比对（diff_row_counts 纯函数）──────────


def test_row_counts_equal_is_consistent():
    out = diff_row_counts(
        {"bot8p_messages": 10, "bot8p_route_logs": 7},
        {"bot8p_messages": 10, "bot8p_route_logs": 7},
    )
    assert out["row_count_consistent"] is True
    assert out["row_count_mismatch"] == {}


def test_row_counts_mismatch_caught():
    """一库 messages 比另一库少 → 写丢，必须报 mismatch、判不一致。"""
    out = diff_row_counts(
        {"bot8p_messages": 10, "bot8p_route_logs": 7},
        {"bot8p_messages": 9, "bot8p_route_logs": 7},
    )
    assert out["row_count_consistent"] is False
    assert out["row_count_mismatch"] == {
        "bot8p_messages": {"moii": 10, "bot8p": 9}
    }


def test_row_counts_table_only_one_side_ignored():
    """表仅一库存在（切库前 moii 无 messages）→ 不在交集 → 不误报。"""
    out = diff_row_counts(
        {},                                # moii 库没这两张表
        {"bot8p_messages": 5, "bot8p_route_logs": 3},
    )
    assert out["row_count_consistent"] is True
    assert out["row_count_mismatch"] == {}


# ── B11：不一致冷却状态机（_local/F7_cooldown.flag）──────────────────────


@pytest.fixture
def cooldown_tmp(tmp_path, monkeypatch):
    """把 COOLDOWN_FLAG 指到临时文件，隔离每个用例。"""
    flag = tmp_path / "_local" / "F7_cooldown.flag"
    monkeypatch.setattr(reconcile_mod, "COOLDOWN_FLAG", flag)
    return flag


def _now():
    from datetime import datetime, timezone
    return datetime(2026, 5, 28, 12, 0, 0, tzinfo=timezone.utc)


def test_cooldown_inactive_when_no_flag(cooldown_tmp):
    assert cooldown_active(_now()) is False
    assert ack_cooldown(_now()) is False  # 无 flag 可 ack


def test_cooldown_active_after_incident(cooldown_tmp):
    now = _now()
    record_incident(now)
    assert cooldown_tmp.exists()
    assert cooldown_active(now) is True


def test_cooldown_expires_after_24h(cooldown_tmp):
    from datetime import timedelta
    now = _now()
    record_incident(now)
    assert cooldown_active(now + timedelta(hours=23)) is True
    assert cooldown_active(now + timedelta(hours=25)) is False


def test_ack_clears_cooldown(cooldown_tmp):
    now = _now()
    record_incident(now)
    assert cooldown_active(now) is True
    assert ack_cooldown(now) is True
    assert cooldown_active(now) is False  # ack 后不再抑制


def test_incident_after_ack_realerts(cooldown_tmp):
    """ack 后再次不一致 → 视为新事件重新告警（cooldown 重新生效，first_seen 刷新）。"""
    from datetime import timedelta
    import json
    now = _now()
    record_incident(now)
    ack_cooldown(now)
    later = now + timedelta(hours=30)
    record_incident(later)
    assert cooldown_active(later) is True
    state = json.loads(cooldown_tmp.read_text(encoding="utf-8"))
    assert state["acked"] is False
    assert state["first_seen"] == later.isoformat()


def test_drift_breakdown_multi_rids_per_bucket():
    """多 rid 都漂同一字段 → 同一桶聚合，sorted 输出。"""
    moii = [_full_row("rB", store_id="A"), _full_row("rA", store_id="A")]
    bot8p = [_full_row("rB", store_id="X"), _full_row("rA", store_id="Y")]
    out = diff_audit_rows(moii, bot8p)
    # sorted
    assert out["drift_breakdown"]["store_drift"] == ["rA", "rB"]


# ── sched_prefix_drift 桶（M2-T3.D，DEC-B）────────────────────────────────
#
# sched: 前缀的 rid 来自后台调度器（告警引擎），不应混入 user-facing 的字段漂移桶。
# classify_payload_diff 先检测 sched: 前缀 → 路由到 sched_prefix_drift → continue，
# 跳过 per-field 分类。这样 oncall 看 result_drift / status_drift 等桶时不含调度噪音。


def test_sched_rid_routed_to_sched_bucket_not_user_field_buckets():
    """sched: 前缀 rid → 落 sched_prefix_drift，不泄漏到 result_drift 等字段桶。

    验证两条路径：
    1. sched:alert:T1:S1 有 result 漂移，但因前缀拦截不进 result_drift
    2. req_user_42 有 status 漂移，正常落 status_drift（非 sched: 路径不受影响）
    """
    moii_rows = [
        {"request_id": "sched:alert:T1:S1", "store_id": "S1", "status": "executed",
         "operator_id": "system:alert", "tool_name": "m2.alert.device_offline",
         "result": {"a": 1}, "confirm_token": None},
        {"request_id": "req_user_42", "store_id": "S9", "status": "executed",
         "operator_id": "u1", "tool_name": "t", "result": {"x": 1}, "confirm_token": None},
    ]
    bot8p_rows = [
        {"request_id": "sched:alert:T1:S1", "store_id": "S1", "status": "executed",
         "operator_id": "system:alert", "tool_name": "m2.alert.device_offline",
         "result": {"a": 2}, "confirm_token": None},   # result drift on a sched rid
        {"request_id": "req_user_42", "store_id": "S9", "status": "failed",  # status drift on user rid
         "operator_id": "u1", "tool_name": "t", "result": {"x": 1}, "confirm_token": None},
    ]
    buckets = classify_payload_diff(moii_rows, bot8p_rows, ["sched:alert:T1:S1", "req_user_42"])

    # sched rid must be routed to its own bucket
    assert buckets["sched_prefix_drift"] == ["sched:alert:T1:S1"]
    # sched rid must NOT leak into user field buckets despite its result drift
    assert "sched:alert:T1:S1" not in buckets["result_drift"]
    assert "sched:alert:T1:S1" not in buckets["status_drift"]
    assert "sched:alert:T1:S1" not in buckets["store_drift"]
    assert "sched:alert:T1:S1" not in buckets["params_only_drift"]
    # user rid still classified normally (status drift)
    assert "req_user_42" in buckets["status_drift"]
    assert "req_user_42" not in buckets["sched_prefix_drift"]


def test_sched_prefix_drift_bucket_present_when_empty():
    """sched_prefix_drift 桶必须始终存在于返回 dict（即便无 sched: rid）。"""
    moii_rows = [_full_row("req_1", store_id="A")]
    bot8p_rows = [_full_row("req_1", store_id="B")]
    buckets = classify_payload_diff(moii_rows, bot8p_rows, ["req_1"])
    assert "sched_prefix_drift" in buckets
    assert buckets["sched_prefix_drift"] == []


def test_sched_prefix_drift_multiple_sched_rids_sorted():
    """多个 sched: rid → 都进 sched_prefix_drift，sorted 输出。"""
    diff_rids = ["sched:Z", "sched:A", "sched:M"]
    buckets = classify_payload_diff([], [], diff_rids)
    assert buckets["sched_prefix_drift"] == ["sched:A", "sched:M", "sched:Z"]
    # 所有 user-facing 桶为空
    for bucket in ("store_drift", "status_drift", "operator_drift",
                   "tool_drift", "result_drift", "confirm_token_drift", "params_only_drift"):
        assert buckets[bucket] == [], f"{bucket} should be empty, got {buckets[bucket]}"
