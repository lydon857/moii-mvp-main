"""#425 policy_history writer 单测 — DB 用 mock 隔离。"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from engine.multi_policy import policy_history


class _AcquireCtx:
    """模拟 asyncpg pool.acquire() 上下文管理器。"""

    def __init__(self, conn):
        self._conn = conn

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *args):
        return False


class _TxnCtx:
    """模拟 asyncpg conn.transaction() 上下文管理器（不做实际事务）。"""

    async def __aenter__(self):
        return None

    async def __aexit__(self, *args):
        return False


class _FakeRow:
    """模拟 asyncpg.Record：__getitem__ 取列；__bool__ 永真。"""

    def __init__(self, data: dict):
        self._data = data

    def __getitem__(self, k):
        return self._data[k]

    def __bool__(self):
        return True


def _make_db_mock(existing_value: str | None = None):
    """构造 pool.acquire() 返回的 conn mock：fetchrow 返 existing，execute 记录写入。

    conn.transaction() 返回 no-op async context manager（事务测试由 PG 层负责，本地 mock 不验）。
    """
    conn = AsyncMock()
    if existing_value is None:
        conn.fetchrow.return_value = None
    else:
        conn.fetchrow.return_value = _FakeRow({"value": existing_value})
    conn.execute = AsyncMock(return_value=None)
    conn.transaction = MagicMock(return_value=_TxnCtx())

    pool = MagicMock()
    pool.acquire = MagicMock(return_value=_AcquireCtx(conn))
    return pool, conn


@pytest.mark.asyncio
async def test_record_returns_false_for_empty_paper_id():
    out = await policy_history.record_policy_choice("", "warm", "abc")
    assert out is False


@pytest.mark.asyncio
async def test_record_returns_false_for_empty_policy_id():
    out = await policy_history.record_policy_choice("paper-1", "", "abc")
    assert out is False


@pytest.mark.asyncio
async def test_record_appends_to_empty_history():
    db, conn = _make_db_mock(existing_value=None)
    with patch("engine.multi_policy.policy_history.get_pool", AsyncMock(return_value=db)):
        ok = await policy_history.record_policy_choice("paper-1", "warm", "q1")
    assert ok is True
    args, _ = conn.execute.call_args
    # execute(query, paper_id, category, key, value) → args[4] 是 value JSON
    value = json.loads(args[4])
    assert len(value) == 1
    assert value[0]["policy_id"] == "warm"
    assert value[0]["qhash"] == "q1"


@pytest.mark.asyncio
async def test_record_appends_to_existing_history():
    existing = json.dumps([
        {"policy_id": "professional", "qhash": "q0", "ts": "2026-05-01T00:00:00Z"},
    ])
    db, conn = _make_db_mock(existing_value=existing)
    with patch("engine.multi_policy.policy_history.get_pool", AsyncMock(return_value=db)):
        ok = await policy_history.record_policy_choice("paper-1", "warm", "q1")
    assert ok is True
    args, _ = conn.execute.call_args
    value = json.loads(args[4])
    assert len(value) == 2
    assert value[1]["policy_id"] == "warm"


@pytest.mark.asyncio
async def test_record_truncates_history_to_max_50():
    existing = json.dumps([
        {"policy_id": "warm", "qhash": f"q{i}", "ts": "x"} for i in range(50)
    ])
    db, conn = _make_db_mock(existing_value=existing)
    with patch("engine.multi_policy.policy_history.get_pool", AsyncMock(return_value=db)):
        await policy_history.record_policy_choice("paper-1", "concise", "q_new")
    args, _ = conn.execute.call_args
    value = json.loads(args[4])
    assert len(value) == 50  # 截断到上限
    assert value[-1]["policy_id"] == "concise"  # 最新在末尾


@pytest.mark.asyncio
async def test_record_handles_corrupted_json_gracefully():
    """旧 value 不是合法 JSON → 视为空 history，不抛。"""
    db, conn = _make_db_mock(existing_value="not-json-{{{")
    with patch("engine.multi_policy.policy_history.get_pool", AsyncMock(return_value=db)):
        ok = await policy_history.record_policy_choice("paper-1", "warm", "q")
    assert ok is True
    args, _ = conn.execute.call_args
    value = json.loads(args[4])
    assert len(value) == 1


@pytest.mark.asyncio
async def test_record_swallows_db_exception():
    """DB 抛异常 → False，不阻断 dispatcher 主流程。"""
    with patch(
        "engine.multi_policy.policy_history.get_pool",
        AsyncMock(side_effect=RuntimeError("db down")),
    ):
        ok = await policy_history.record_policy_choice("paper-1", "warm", "q")
    assert ok is False


