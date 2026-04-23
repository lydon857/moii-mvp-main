"""W4 E1 (#93) — escalate_store 单测

覆盖 create_event / get_event / list_pending / mark_dispatched / update_status
+ 异常吞咽（DB 挂了不阻塞 guidance）。
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _make_pool_mock(conn: MagicMock) -> MagicMock:
    pool = MagicMock()

    class _AcquireCtx:
        async def __aenter__(self_inner):
            return conn
        async def __aexit__(self_inner, *a):
            return False

    pool.acquire = MagicMock(return_value=_AcquireCtx())
    return pool


# ── _row_to_dict / _rowcount 纯函数 ─────────────────

def test_row_to_dict_parses_tried_step_ids_string():
    from memory.escalate_store import _row_to_dict
    d = _row_to_dict({"tried_step_ids": '["step-1","step-2"]', "id": 7})
    assert d["tried_step_ids"] == ["step-1", "step-2"]


def test_row_to_dict_handles_malformed_json():
    from memory.escalate_store import _row_to_dict
    d = _row_to_dict({"tried_step_ids": "{nope"})
    assert d["tried_step_ids"] == []


def test_row_to_dict_passes_through_list():
    from memory.escalate_store import _row_to_dict
    d = _row_to_dict({"tried_step_ids": ["step-1"]})
    assert d["tried_step_ids"] == ["step-1"]


def test_rowcount_parses_execute_result():
    from memory.escalate_store import _rowcount
    assert _rowcount("UPDATE 1") == 1
    assert _rowcount("UPDATE 0") == 0
    assert _rowcount("INSERT 0 3") == 3
    assert _rowcount("") == 0
    assert _rowcount(None) == 0


# ── create_event 写路径 ────────────────────────────

@pytest.mark.asyncio
async def test_create_event_inserts_and_returns_id():
    from memory import escalate_store

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"id": 1234})
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        event_id = await escalate_store.create_event(
            session_id=42,
            room_id="room-PC017-conv-abc",
            fault_id="fault-01",
            machine_no="PC017",
            tried_step_ids=["step-1", "step-2"],
            duration_sec=87,
            suggested_action="换电源测试",
        )

    assert event_id == 1234
    args = conn.fetchrow.await_args.args
    sql = args[0]
    assert "INSERT INTO escalate_events" in sql
    assert "RETURNING id" in sql
    # 位置参数对齐：session_id, room_id, fault_id, machine_no, game, error,
    # tried_step_ids, duration_sec, suggested_action
    assert args[1:5] == (42, "room-PC017-conv-abc", "fault-01", "PC017")
    assert args[5] is None and args[6] is None  # game/error 默认 None
    assert json.loads(args[7]) == ["step-1", "step-2"]
    assert args[8] == 87
    assert args[9] == "换电源测试"


@pytest.mark.asyncio
async def test_create_event_missing_room_returns_none():
    from memory import escalate_store

    with patch("memory.escalate_store.get_pool", new=AsyncMock()) as mock_pool:
        result = await escalate_store.create_event(
            session_id=1, room_id="", fault_id="fault-01",
            machine_no="PC1", tried_step_ids=[], duration_sec=0,
        )
    assert result is None
    mock_pool.assert_not_awaited()  # 早退，不连 DB


@pytest.mark.asyncio
async def test_create_event_missing_fault_returns_none():
    from memory import escalate_store

    with patch("memory.escalate_store.get_pool", new=AsyncMock()) as mock_pool:
        result = await escalate_store.create_event(
            session_id=1, room_id="room-x-y", fault_id="",
            machine_no="PC1", tried_step_ids=[], duration_sec=0,
        )
    assert result is None
    mock_pool.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_event_db_exception_swallowed_returns_none():
    """DB 挂了 → 不抛，返回 None；guidance 主流程拿 event_id=0 继续。"""
    from memory import escalate_store

    with patch(
        "memory.escalate_store.get_pool",
        new=AsyncMock(side_effect=RuntimeError("pg down")),
    ):
        result = await escalate_store.create_event(
            session_id=1, room_id="room-x", fault_id="fault-01",
            machine_no="PC1", tried_step_ids=["step-1"], duration_sec=10,
        )
    assert result is None


@pytest.mark.asyncio
async def test_create_event_normalizes_none_tried_steps():
    from memory import escalate_store

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"id": 1})
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        await escalate_store.create_event(
            session_id=None, room_id="room-x", fault_id="fault-01",
            machine_no=None, tried_step_ids=None,  # type: ignore[arg-type]
            duration_sec=0,
        )

    args = conn.fetchrow.await_args.args
    assert json.loads(args[7]) == []


# ── get_event ──────────────────────────────────────

@pytest.mark.asyncio
async def test_get_event_returns_dict():
    from memory import escalate_store

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "id": 5, "fault_id": "fault-01",
        "tried_step_ids": '["step-1"]',
    })
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        result = await escalate_store.get_event(5)

    assert result["id"] == 5
    assert result["tried_step_ids"] == ["step-1"]


@pytest.mark.asyncio
async def test_get_event_not_found():
    from memory import escalate_store

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        result = await escalate_store.get_event(999)
    assert result is None


# ── list_pending ───────────────────────────────────

@pytest.mark.asyncio
async def test_list_pending_no_filter():
    from memory import escalate_store

    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[
        {"id": 1, "tried_step_ids": '["step-1"]'},
        {"id": 2, "tried_step_ids": "[]"},
    ])
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        rows = await escalate_store.list_pending(limit=10)

    assert len(rows) == 2
    assert rows[0]["tried_step_ids"] == ["step-1"]
    args = conn.fetch.await_args.args
    assert "status = 'pending'" in args[0]
    assert "session_id" not in args[0].split("WHERE", 1)[1]
    assert args[1] == 10


@pytest.mark.asyncio
async def test_list_pending_with_session_filter():
    from memory import escalate_store

    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        await escalate_store.list_pending(limit=5, site_session_id=42)

    args = conn.fetch.await_args.args
    assert "session_id = $1" in args[0]
    assert args[1] == 42
    assert args[2] == 5


# ── mark_dispatched / update_status ────────────────

@pytest.mark.asyncio
async def test_mark_dispatched_returns_true_on_update():
    from memory import escalate_store

    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 1")
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        ok = await escalate_store.mark_dispatched(7)

    assert ok is True
    args = conn.execute.await_args.args
    sql = " ".join(args[0].split())
    assert "status = 'dispatched'" in sql
    assert "external_dispatched_at = NOW()" in sql
    assert "AND status = 'pending'" in sql  # 幂等保护
    assert args[1] == 7


@pytest.mark.asyncio
async def test_mark_dispatched_idempotent_returns_false():
    from memory import escalate_store

    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 0")  # 已 dispatched
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        ok = await escalate_store.mark_dispatched(7)

    assert ok is False


@pytest.mark.asyncio
async def test_update_status_rejects_invalid():
    from memory import escalate_store

    with pytest.raises(ValueError):
        await escalate_store.update_status(1, "weird")


@pytest.mark.asyncio
async def test_update_status_writes_when_valid():
    from memory import escalate_store

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"status": "pending"})
    conn.execute = AsyncMock(return_value="UPDATE 1")
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        ok = await escalate_store.update_status(7, "closed")

    assert ok is True
    args = conn.execute.await_args.args
    # WHERE id=$1 AND status=$3
    assert args[1] == 7 and args[2] == "closed" and args[3] == "pending"


@pytest.mark.asyncio
async def test_update_status_rejects_backward_transition():
    """closed → pending 非法转移，不写 DB 返 False"""
    from memory import escalate_store

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"status": "closed"})
    conn.execute = AsyncMock(return_value="UPDATE 1")  # 不应被调用
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        ok = await escalate_store.update_status(9, "pending")

    assert ok is False
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_status_returns_false_when_row_missing():
    from memory import escalate_store

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock(return_value="UPDATE 1")
    pool = _make_pool_mock(conn)

    with patch("memory.escalate_store.get_pool", new=AsyncMock(return_value=pool)):
        ok = await escalate_store.update_status(999, "closed")

    assert ok is False
    conn.execute.assert_not_awaited()
