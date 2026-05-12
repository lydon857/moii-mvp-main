"""W4 F2 (#96) — user_ticket_store 单测"""

from __future__ import annotations

import json
from datetime import datetime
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


# ── gen_ticket_no ──────────────────────────────────

def test_gen_ticket_no_format():
    from memory.user_ticket_store import gen_ticket_no
    no = gen_ticket_no(datetime(2026, 4, 22, 14, 5, 33))
    # 前 16 位 = TK + YYYYMMDDHHMMSS；后 4 位为随机后缀（0000-9999）
    assert no.startswith("TK20260422140533")
    assert len(no) == 20
    assert no[16:].isdigit()


def test_gen_ticket_no_uses_now_when_omitted():
    from memory.user_ticket_store import gen_ticket_no
    no = gen_ticket_no()
    assert no.startswith("TK") and len(no) == 20


def test_gen_ticket_no_has_random_suffix_for_collision_resistance():
    from memory.user_ticket_store import gen_ticket_no
    fixed = datetime(2026, 4, 22, 14, 5, 33)
    seen = {gen_ticket_no(fixed) for _ in range(100)}
    # 同秒 100 次调用，随机后缀应产出多个不同值（概率性，≥50 近乎必然）
    assert len(seen) >= 50, f"同秒 100 次只生成 {len(seen)} 个唯一号，碰撞严重"


# ── _row_to_dict / _rowcount ───────────────────────

def test_row_to_dict_parses_jsonb_columns():
    from memory.user_ticket_store import _row_to_dict
    d = _row_to_dict({
        "id": 1,
        "step_ids": '["step-1","step-2"]',
        "script_result": '{"ok":true}',
    })
    assert d["step_ids"] == ["step-1", "step-2"]
    assert d["script_result"] == {"ok": True}


def test_row_to_dict_handles_malformed_jsonb():
    from memory.user_ticket_store import _row_to_dict
    d = _row_to_dict({"step_ids": "{nope", "script_result": "{nope"})
    assert d["step_ids"] == []
    assert d["script_result"] is None


def test_rowcount_parses_execute_result():
    from memory.user_ticket_store import _rowcount
    assert _rowcount("UPDATE 1") == 1
    assert _rowcount("INSERT 0 1") == 1
    assert _rowcount(None) == 0


# ── create_ticket ──────────────────────────────────

@pytest.mark.asyncio
async def test_create_ticket_inserts_with_all_fields():
    from memory import user_ticket_store

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"id": 7})
    pool = _make_pool_mock(conn)

    with patch("memory.user_ticket_store.get_pool", new=AsyncMock(return_value=pool)):
        ticket_id = await user_ticket_store.create_ticket(
            site_id="store-1",
            reason="电脑不开机",
            paper_id="CARD001",
            machine_no="PC017",
            session_id=42,
            fault_id="fault-01",
            step_ids=["step-1", "step-2"],
            execution_mode="guided",
            script_result={"summary": "ok"},
            ticket_no="TK20260422100000",
        )

    assert ticket_id == 7
    args = conn.fetchrow.await_args.args
    assert "INSERT INTO user_tickets" in args[0]
    assert args[1] == "TK20260422100000"
    assert args[2] == "CARD001"
    assert args[3] == "store-1"
    assert args[4] == "PC017"
    assert args[5] == "电脑不开机"
    assert args[6] == 42
    assert args[7] == "fault-01"
    assert json.loads(args[8]) == ["step-1", "step-2"]
    assert args[9] == "guided"
    assert json.loads(args[10]) == {"summary": "ok"}


@pytest.mark.asyncio
async def test_create_ticket_missing_required_returns_none():
    from memory import user_ticket_store

    with patch("memory.user_ticket_store.get_pool", new=AsyncMock()) as mock_pool:
        result = await user_ticket_store.create_ticket(
            site_id="", reason="xx",
        )
    assert result is None
    mock_pool.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_ticket_invalid_mode_raises():
    from memory import user_ticket_store
    with pytest.raises(ValueError):
        await user_ticket_store.create_ticket(
            site_id="s", reason="r", execution_mode="bogus",
        )


@pytest.mark.asyncio
async def test_create_ticket_db_failure_returns_none():
    from memory import user_ticket_store

    with patch(
        "memory.user_ticket_store.get_pool",
        new=AsyncMock(side_effect=RuntimeError("pg down")),
    ):
        result = await user_ticket_store.create_ticket(
            site_id="store-1", reason="x",
        )
    assert result is None


@pytest.mark.asyncio
async def test_create_ticket_normalizes_none_step_ids_and_script():
    from memory import user_ticket_store

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"id": 1})
    pool = _make_pool_mock(conn)

    with patch("memory.user_ticket_store.get_pool", new=AsyncMock(return_value=pool)):
        await user_ticket_store.create_ticket(
            site_id="store-1", reason="x",
            step_ids=None, script_result=None,
        )

    args = conn.fetchrow.await_args.args
    assert json.loads(args[8]) == []
    assert args[10] is None


# ── list_tickets ───────────────────────────────────

@pytest.mark.asyncio
async def test_list_tickets_no_status_filter():
    from memory import user_ticket_store

    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[{"id": 1, "step_ids": "[]"}])
    pool = _make_pool_mock(conn)

    with patch("memory.user_ticket_store.get_pool", new=AsyncMock(return_value=pool)):
        rows = await user_ticket_store.list_tickets(site_id="store-1", limit=10)

    assert len(rows) == 1
    args = conn.fetch.await_args.args
    assert "site_id = $1" in args[0]
    assert args[1] == "store-1"
    assert args[2] == 10


@pytest.mark.asyncio
async def test_list_tickets_with_status_filter():
    from memory import user_ticket_store

    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    pool = _make_pool_mock(conn)

    with patch("memory.user_ticket_store.get_pool", new=AsyncMock(return_value=pool)):
        await user_ticket_store.list_tickets(
            site_id="store-1", status="pending", limit=5,
        )

    args = conn.fetch.await_args.args
    assert "status = $2" in args[0]
    assert args[2] == "pending"


@pytest.mark.asyncio
async def test_list_tickets_invalid_status_raises():
    from memory import user_ticket_store
    with pytest.raises(ValueError):
        await user_ticket_store.list_tickets(site_id="s", status="bogus")


@pytest.mark.asyncio
async def test_list_tickets_no_site_returns_empty():
    from memory import user_ticket_store
    rows = await user_ticket_store.list_tickets(site_id="")
    assert rows == []


# ── update_status ──────────────────────────────────

@pytest.mark.asyncio
async def test_update_status_invalid_raises():
    from memory import user_ticket_store
    with pytest.raises(ValueError):
        await user_ticket_store.update_status(1, "bogus")


@pytest.mark.asyncio
async def test_update_status_resolved_sets_resolved_at():
    from memory import user_ticket_store

    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 1")
    pool = _make_pool_mock(conn)

    with patch("memory.user_ticket_store.get_pool", new=AsyncMock(return_value=pool)):
        ok = await user_ticket_store.update_status(7, "resolved", assigned_to="网管A")

    assert ok is True
    sql = " ".join(conn.execute.await_args.args[0].split())
    assert "resolved_at = NOW()" in sql
    assert "status = $2" in sql


@pytest.mark.asyncio
async def test_update_status_assigned_does_not_touch_resolved_at():
    from memory import user_ticket_store

    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 1")
    pool = _make_pool_mock(conn)

    with patch("memory.user_ticket_store.get_pool", new=AsyncMock(return_value=pool)):
        await user_ticket_store.update_status(7, "assigned")

    sql = " ".join(conn.execute.await_args.args[0].split())
    assert "resolved_at" not in sql
