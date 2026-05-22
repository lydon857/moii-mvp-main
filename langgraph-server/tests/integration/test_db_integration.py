"""场景 1：PostgreSQL 真实交互集成测试。

验证：
- 表自动建表幂等性
- 审计日志真实写入 + JSONB 解析
- memory_facts CRUD + UNIQUE 约束
- 连接池并发安全
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest


# ── 1.1 表自动建表幂等性 ──


async def test_ensure_tables_created(db_conn):
    """get_pool() 触发 _ensure_database() 后，核心表应全部存在。"""
    expected_tables = {
        "bot8p_audit_log",
        "memory_facts",
        "memory_profiles",
        "unresolved_questions",
    }
    rows = await db_conn.fetch(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'public' AND table_name = ANY($1)",
        list(expected_tables),
    )
    actual = {r["table_name"] for r in rows}
    assert expected_tables <= actual, f"缺少表: {expected_tables - actual}"


async def test_ensure_tables_idempotent(db_pool):
    """第二次调用 get_pool() 不应报错（幂等）。"""
    from core.db_pool import get_pool

    pool = await get_pool()
    assert pool is not None
    pool2 = await get_pool()
    assert pool2 is pool


# ── 1.2 审计日志真实写入 ──


async def test_audit_log_real_insert(db_conn):
    """_write_rows 将审计数据写入 bot8p_audit_log，验证 JSONB 字段。

    覆盖 **schema 形态 A（moii ALTER 形）**：postgres-init/03 + 04 跑完后
    `store_id` / `request_id` 是 nullable 加列，CI 自动建表（`_ensure_bot8p_audit_table`）
    也走这一形。codex round-2 Finding #1：本测试断言这一形下 _write_rows 不违反约束、
    且 store_id / request_id 正确落列（非 NULL）。
    """
    from apps.bot8p.audit import _write_rows

    # PR139 review #3 P1.1 / PR158 P1：tuple 顺序与 audit._write_rows INSERT 列对齐 ——
    # (operator_id, store_id, request_id, intent, tool_name, params, result, status, created_at)
    # 第 9 个 created_at 由 app 层生成，同绑 created_at/executed_at（$9）。
    created_at = datetime.now(timezone.utc)
    rows = [
        (
            "operator-001",
            "store-test-001",
            "rid-test-001",
            "shift_report",
            "manager.shift",
            json.dumps({"date": "today"}),
            json.dumps({"revenue": 1234.56}),
            "executed",
            created_at,
        ),
    ]
    await _write_rows(rows)

    record = await db_conn.fetchrow(
        "SELECT * FROM bot8p_audit_log WHERE operator_id = 'operator-001'"
    )
    assert record is not None
    assert record["intent"] == "shift_report"
    assert record["tool_name"] == "manager.shift"
    assert record["status"] == "executed"
    assert record["store_id"] == "store-test-001"
    assert record["request_id"] == "rid-test-001"
    params = json.loads(record["params"])
    assert params == {"date": "today"}
    result = json.loads(record["result"])
    assert result["revenue"] == 1234.56
    # PR158 P1：created_at 由 app 层落库，且与 executed_at 同值（同绑 $9）
    assert record["created_at"] == record["executed_at"]
    assert record["created_at"] == created_at


async def test_audit_log_write_against_bot8p_notnull_schema(db_conn):
    """覆盖 **schema 形态 B（bot8p 新库 NOT NULL 形）**：F7 cutover 后
    bot8p 库走 `postgres-init/01-create-bot8p-tables.sql` 的 NOT NULL DDL
    （`store_id` / `request_id` 都 NOT NULL）。codex round-2 Finding #1：必须
    断言 `_write_rows` 在这一形下也不违反 NOT NULL、且字段正确落列。

    实现做法：DROP 现有 moii ALTER 形表 → CREATE bot8p 01 NOT NULL 形 →
    走真实 `_write_rows` 链路，try/finally 还原回 moii ALTER 形，让后续测试不爆。
    """
    from apps.bot8p.audit import _write_rows
    from core.db_pool import _ensure_bot8p_audit_table

    await db_conn.execute("DROP TABLE IF EXISTS bot8p_audit_log CASCADE")
    # 1:1 复刻 postgres-init/01-create-bot8p-tables.sql 的 audit_log DDL
    await db_conn.execute("""
        CREATE TABLE bot8p_audit_log (
            id              bigserial PRIMARY KEY,
            operator_id     text NOT NULL,
            store_id        text NOT NULL,
            intent          text,
            tool_name       text,
            params          jsonb,
            result          jsonb,
            confirm_token   text,
            status          text NOT NULL,
            request_id      text NOT NULL,
            created_at      timestamptz DEFAULT now(),
            executed_at     timestamptz
        )
    """)
    try:
        rows = [
            (
                "operator-notnull",
                "store-notnull-001",
                "rid-notnull-001",
                "shift_report",
                "manager.shift",
                json.dumps({"date": "today"}),
                json.dumps({"revenue": 9999.99}),
                "executed",
                datetime.now(timezone.utc),
            ),
        ]
        # 关键断言：NOT NULL 形下 _write_rows 不抛 NotNullViolation
        await _write_rows(rows)

        record = await db_conn.fetchrow(
            "SELECT * FROM bot8p_audit_log WHERE operator_id = 'operator-notnull'"
        )
        assert record is not None, "NOT NULL schema 下 _write_rows 应当成功写入"
        # store_id / request_id 必须非空（NOT NULL 列）
        assert record["store_id"] == "store-notnull-001"
        assert record["request_id"] == "rid-notnull-001"
        assert record["store_id"] is not None
        assert record["request_id"] is not None
        assert record["status"] == "executed"
        assert json.loads(record["result"])["revenue"] == 9999.99
    finally:
        # 还原成 moii ALTER 形 —— 后续测试预期这一形（_ensure_bot8p_audit_table 默认）
        await db_conn.execute("DROP TABLE IF EXISTS bot8p_audit_log CASCADE")
        await _ensure_bot8p_audit_table(db_conn)


async def test_audit_log_empty_rows_noop(db_conn):
    """空 rows 不应写入任何数据。"""
    from apps.bot8p.audit import _write_rows

    await _write_rows([])
    count = await db_conn.fetchval("SELECT COUNT(*) FROM bot8p_audit_log")
    assert count == 0


# ── 1.3 memory_facts CRUD + 约束 ──


async def test_memory_facts_crud(db_conn):
    """memory_facts 完整 CRUD：INSERT → SELECT → UPDATE → DELETE。"""
    await db_conn.execute(
        """
        INSERT INTO memory_facts (paper_id, category, key, value, value_type, confidence, source)
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        """,
        "paper-001", "preference", "favorite_color", "blue", "string", 0.8, "explicit",
    )

    row = await db_conn.fetchrow(
        "SELECT * FROM memory_facts WHERE paper_id = 'paper-001' AND key = 'favorite_color'"
    )
    assert row is not None
    assert row["value"] == "blue"
    assert row["confidence"] == pytest.approx(0.8)

    await db_conn.execute(
        "UPDATE memory_facts SET value = $1, updated_at = NOW() WHERE id = $2",
        "red", row["id"],
    )
    updated = await db_conn.fetchrow("SELECT value FROM memory_facts WHERE id = $1", row["id"])
    assert updated["value"] == "red"

    await db_conn.execute("DELETE FROM memory_facts WHERE id = $1", row["id"])
    deleted = await db_conn.fetchrow("SELECT 1 FROM memory_facts WHERE id = $1", row["id"])
    assert deleted is None


async def test_memory_facts_unique_constraint(db_conn):
    """UNIQUE(paper_id, category, key) 约束应阻止重复插入。"""
    await db_conn.execute(
        """
        INSERT INTO memory_facts (paper_id, category, key, value)
        VALUES ('paper-002', 'habit', 'smoking', 'no')
        """,
    )

    with pytest.raises(Exception, match="unique|duplicate"):
        await db_conn.execute(
            """
            INSERT INTO memory_facts (paper_id, category, key, value)
            VALUES ('paper-002', 'habit', 'smoking', 'yes')
            """,
        )

    await db_conn.execute("DELETE FROM memory_facts WHERE paper_id = 'paper-002'")


# ── 1.4 连接池并发安全 ──


async def test_pool_concurrent_access(db_pool):
    """10 个协程并发获取连接执行查询，无死锁无泄漏。"""

    async def _query(i: int) -> int:
        async with db_pool.acquire() as conn:
            return await conn.fetchval("SELECT $1::int", i)

    results = await asyncio.gather(*[_query(i) for i in range(10)])
    assert results == list(range(10))
