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
    """_write_rows 将审计数据写入 bot8p_audit_log，验证 JSONB 字段。"""
    from apps.bot8p.audit import _write_rows

    rows = [
        (
            "operator-001",
            "shift_report",
            "manager.shift",
            json.dumps({"date": "today"}),
            json.dumps({"revenue": 1234.56}),
            "executed",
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
    params = json.loads(record["params"])
    assert params == {"date": "today"}
    result = json.loads(record["result"])
    assert result["revenue"] == 1234.56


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
