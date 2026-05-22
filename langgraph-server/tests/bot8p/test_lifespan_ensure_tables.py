"""F7：lifespan 启动期校验 bot8p 库 5 张表齐全（apps.bot8p.main._ensure_bot8p_tables）。

为何重要：切库（DB_NAME=bot8p）后若 postgres-init 没跑、缺表，审计/会话会静默写失败，
直到双跑 reconcile 才暴露一库数据全丢。本测试锁死"缺表即启动 raise"的 fail-fast 行为。
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from apps.bot8p.main import _ensure_bot8p_tables, _BOT8P_REQUIRED_TABLES


def _mock_pool_with_tables(tablenames: list[str]):
    """构造一个 get_pool() mock：conn.fetch 返回给定 tablename 行集。"""
    conn = AsyncMock()
    conn.fetch.return_value = [{"tablename": t} for t in tablenames]

    class _Acquire:
        async def __aenter__(self):
            return conn
        async def __aexit__(self, *a):
            return False

    pool = MagicMock()
    pool.acquire.side_effect = lambda: _Acquire()

    async def _get_pool():
        return pool

    return _get_pool, conn


@pytest.mark.asyncio
async def test_noop_when_db_name_not_bot8p(monkeypatch):
    """DB_NAME=moii（切库前形态）→ 直接返回，不碰连接池。"""
    monkeypatch.setenv("DB_NAME", "moii")
    get_pool, conn = _mock_pool_with_tables([])
    with patch("core.db_pool.get_pool", side_effect=get_pool):
        await _ensure_bot8p_tables()
    conn.fetch.assert_not_called()


@pytest.mark.asyncio
async def test_ok_when_all_tables_present(monkeypatch):
    """DB_NAME=bot8p 且 5 表齐全 → 正常返回。"""
    monkeypatch.setenv("DB_NAME", "bot8p")
    get_pool, _ = _mock_pool_with_tables(list(_BOT8P_REQUIRED_TABLES))
    with patch("core.db_pool.get_pool", side_effect=get_pool):
        await _ensure_bot8p_tables()  # 不抛即通过


@pytest.mark.asyncio
async def test_raises_when_table_missing(monkeypatch):
    """DB_NAME=bot8p 但缺 bot8p_route_logs → RuntimeError 且消息含缺表名。"""
    monkeypatch.setenv("DB_NAME", "bot8p")
    present = [t for t in _BOT8P_REQUIRED_TABLES if t != "bot8p_route_logs"]
    get_pool, _ = _mock_pool_with_tables(present)
    with patch("core.db_pool.get_pool", side_effect=get_pool):
        with pytest.raises(RuntimeError, match="bot8p_route_logs"):
            await _ensure_bot8p_tables()
