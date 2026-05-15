"""场景 5：审计落库全链路集成测试。

验证：
- schedule_audit → asyncio.create_task → _write_rows → DB 写入
- PII 脱敏落库（手机号/身份证掩码）
- greeting 意图跳过审计
- DB 宕机不阻塞主流程
"""

from __future__ import annotations

import asyncio
import json

import pytest


async def test_schedule_audit_writes_to_db(db_conn, db_pool):
    """schedule_audit fire-and-forget → 最终写入 bot8p_audit_log。"""
    from apps.bot8p.audit import schedule_audit

    state = {
        "site_id": "test-site-001",
        "agent_results": [
            {
                "intent": "shift_report",
                "result": {
                    "answer": "当前班次收入 500 元",
                    "tool_calls": [
                        {
                            "tool": "manager.shift",
                            "args": {"date": "today"},
                            "result": {"success": True, "data": {"revenue": 500}},
                        }
                    ],
                    "success": True,
                },
            }
        ],
    }

    schedule_audit("operator-001", "shift_report", state)

    # 等待 async task 完成
    await asyncio.sleep(0.5)

    rows = await db_conn.fetch(
        "SELECT * FROM bot8p_audit_log WHERE operator_id = 'operator-001'"
    )
    assert len(rows) >= 1
    row = rows[0]
    assert row["intent"] == "shift_report"
    assert row["tool_name"] == "manager.shift"
    assert row["status"] == "executed"


async def test_audit_pii_scrubbing(db_conn):
    """手机号和身份证应在落库前被脱敏。"""
    from apps.bot8p.audit import log_tool_calls

    state = {
        "site_id": "test-site-002",
        "agent_results": [
            {
                "intent": "order_query",
                "result": {
                    "tool_calls": [
                        {
                            "tool": "order.detail",
                            "args": {"phone": "13800138000", "id_card": "110101199001011234"},
                            "result": {"result": "ok", "note": "客户手机13800138000已验证"},
                        }
                    ],
                },
            }
        ],
    }
    await log_tool_calls("operator-002", "order_query", state)

    record = await db_conn.fetchrow(
        "SELECT * FROM bot8p_audit_log WHERE operator_id = 'operator-002'"
    )
    assert record is not None

    params = json.loads(record["params"])
    # 敏感 key 整体掩码
    assert params["phone"] == "***"
    assert params["id_card"] == "***"

    result = json.loads(record["result"])
    # 字符串中的手机号被部分掩码
    assert "13800138000" not in result["note"]
    assert "138****8000" in result["note"]


async def test_audit_skip_greeting(db_conn):
    """greeting 意图不写审计日志。"""
    from apps.bot8p.audit import schedule_audit

    schedule_audit("operator-003", "greeting", {"agent_results": []})
    await asyncio.sleep(0.3)

    count = await db_conn.fetchval(
        "SELECT COUNT(*) FROM bot8p_audit_log WHERE operator_id = 'operator-003'"
    )
    assert count == 0


async def test_audit_db_failure_swallowed():
    """DB 宕机时 log_tool_calls 吞掉异常，不阻塞主流程。"""
    from apps.bot8p import audit
    from core import db_pool as pool_mod

    # 模拟 DB 不可用
    original_get_pool = pool_mod.get_pool

    async def _broken_pool():
        raise ConnectionError("DB 宕机")

    pool_mod.get_pool = _broken_pool
    pool_mod._pool = None
    try:
        # 不应抛异常
        await audit.log_tool_calls("op", "shift_report", {
            "agent_results": [{"result": {"tool_calls": [
                {"tool": "manager.shift", "args": {}, "result": {}}
            ]}}]
        })
    finally:
        pool_mod.get_pool = original_get_pool
