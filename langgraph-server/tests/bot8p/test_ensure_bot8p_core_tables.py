"""bot8p 主库 8 张业务表启动期幂等自愈建表（core.db_pool._ensure_bot8p_core_tables）。

为何重要：postgres-init/*.sql 只在空卷首次初始化时跑，复用旧卷会绕过它 ——
缺表会让 apps.bot8p.main 的两道启动门 fail-fast、容器重启循环。本测试锁死
"启动期幂等补齐 8 张表"的自愈行为，与上游 fail-fast 门互为兜底。
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock

from core.db_pool import _ensure_bot8p_core_tables

# 8 张表 = 5 核心（F7）+ 3 告警（M2-T3），与两道启动门校验集一致。
_EXPECTED_TABLES = (
    "bot8p_operators",
    "bot8p_sessions",
    "bot8p_messages",
    "bot8p_route_logs",
    "bot8p_audit_log",
    "bot8p_alert_rules",
    "bot8p_alert_events",
    "bot8p_store_credentials",
)


def _executed_sql(conn: AsyncMock) -> str:
    """把 conn.execute 的所有调用拼成一个大字符串，便于子串断言。"""
    return "\n".join(str(call.args[0]) for call in conn.execute.await_args_list)


@pytest.mark.asyncio
async def test_creates_all_eight_tables_idempotently():
    """每张表都用 CREATE TABLE IF NOT EXISTS 建（幂等，重复调用安全）。"""
    conn = AsyncMock()
    await _ensure_bot8p_core_tables(conn)
    sql = _executed_sql(conn)
    for table in _EXPECTED_TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql, f"缺建表语句: {table}"


@pytest.mark.asyncio
async def test_create_order_respects_foreign_keys():
    """FK 依赖序：operators 先于 sessions，sessions 先于 messages，messages 先于 route_logs。"""
    conn = AsyncMock()
    await _ensure_bot8p_core_tables(conn)
    sql = _executed_sql(conn)
    pos = {t: sql.index(f"CREATE TABLE IF NOT EXISTS {t}") for t in (
        "bot8p_operators", "bot8p_sessions", "bot8p_messages", "bot8p_route_logs",
    )}
    assert pos["bot8p_operators"] < pos["bot8p_sessions"] < pos["bot8p_messages"] < pos["bot8p_route_logs"]


@pytest.mark.asyncio
async def test_no_psql_meta_commands():
    """不得残留 \\c / \\gexec 等 psql 元命令（asyncpg 不识别，连接已在 bot8p 库）。"""
    conn = AsyncMock()
    await _ensure_bot8p_core_tables(conn)
    sql = _executed_sql(conn)
    assert "\\c" not in sql
    assert "\\gexec" not in sql
