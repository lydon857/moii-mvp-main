"""room_store 单测 — 覆盖 Room CRUD + 孤儿扫描

运行：
    cd langgraph-server
    python -m pytest tests/test_room_store.py -v
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ── 纯函数：id 生成 ────────────────────────────────

def test_build_room_id_format():
    from memory.room_store import build_room_id
    assert build_room_id("PC017", "conv-abc") == "room-PC017-conv-abc"
    assert build_room_id("M1", "1775640108") == "room-M1-1775640108"


# ── _row_to_dict：JSONB 列解析 ─────────────────────

def test_row_to_dict_parses_jsonb_columns():
    from memory.room_store import _row_to_dict
    row = {
        "session_id": 7, "room_id": "room-x-y",
        "participants": '[{"identity":"user-M1","role":"user"}]',
        "guidance_state": '{"fsm_state":"waiting_user"}',
        "livekit_state": None,
    }
    d = _row_to_dict(row)
    assert d["participants"] == [{"identity": "user-M1", "role": "user"}]
    assert d["guidance_state"] == {"fsm_state": "waiting_user"}
    assert d["livekit_state"] is None


def test_row_to_dict_handles_malformed_json():
    from memory.room_store import _row_to_dict
    row = {"guidance_state": "{not-json"}
    d = _row_to_dict(row)
    assert d["guidance_state"] is None  # 不抛，置 None


# ── _rowcount：asyncpg 返回串解析 ───────────────────

def test_rowcount_parses_execute_result():
    from memory.room_store import _rowcount
    assert _rowcount("UPDATE 1") == 1
    assert _rowcount("UPDATE 0") == 0
    assert _rowcount("INSERT 0 3") == 3
    assert _rowcount("") == 0
    assert _rowcount(None) == 0


# ── 写路径：用 patch get_pool 注入 mock 连接 ─────────

def _make_pool_mock(conn: MagicMock) -> MagicMock:
    """把 asyncpg pool.acquire() async-ctxmgr 包成 MagicMock"""
    pool = MagicMock()

    class _AcquireCtx:
        async def __aenter__(self_inner):
            return conn
        async def __aexit__(self_inner, *a):
            return False

    pool.acquire = MagicMock(return_value=_AcquireCtx())
    return pool


@pytest.mark.asyncio
async def test_attach_room_writes_room_id_and_participants():
    """attach_room: 现有 session 无 room_id 时，写入 room_id + 2 人 participants"""
    from memory.room_store import attach_room

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"room_id": None})  # 未绑定
    conn.execute = AsyncMock(return_value="UPDATE 1")

    pool = _make_pool_mock(conn)
    with patch("memory.room_store.get_pool", AsyncMock(return_value=pool)):
        rid = await attach_room(
            session_id=42, machine_no="PC017", conversation_id="conv-1",
        )

    assert rid == "room-PC017-conv-1"
    assert conn.execute.await_count == 1
    call = conn.execute.await_args_list[0]
    # 参数：(sql, session_id, room_id, participants_json)
    assert call.args[1] == 42
    assert call.args[2] == "room-PC017-conv-1"
    participants = json.loads(call.args[3])
    assert participants == [
        {"identity": "user-PC017", "role": "user"},
        {"identity": "agent-moii", "role": "agent"},
    ]


@pytest.mark.asyncio
async def test_attach_room_idempotent_when_already_bound():
    """已挂 room_id 再调用不重写，直接回显旧值"""
    from memory.room_store import attach_room

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"room_id": "room-OLD-conv-1"})
    conn.execute = AsyncMock()

    pool = _make_pool_mock(conn)
    with patch("memory.room_store.get_pool", AsyncMock(return_value=pool)):
        rid = await attach_room(
            session_id=42, machine_no="PC017", conversation_id="conv-1",
        )

    assert rid == "room-OLD-conv-1"
    conn.execute.assert_not_awaited()  # 幂等，不触发写


@pytest.mark.asyncio
async def test_attach_room_returns_none_when_session_missing():
    """session_id 查不到行 → 返回 None + 不 UPDATE"""
    from memory.room_store import attach_room

    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock()

    pool = _make_pool_mock(conn)
    with patch("memory.room_store.get_pool", AsyncMock(return_value=pool)):
        rid = await attach_room(
            session_id=9999, machine_no="PC017", conversation_id="conv-1",
        )

    assert rid is None
    conn.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_attach_room_rejects_empty_inputs():
    from memory.room_store import attach_room
    assert await attach_room(session_id=0, machine_no="PC017", conversation_id="c") is None
    assert await attach_room(session_id=1, machine_no="", conversation_id="c") is None
    assert await attach_room(session_id=1, machine_no="M", conversation_id="") is None


# ── guidance_state ────────────────────────────────

@pytest.mark.asyncio
async def test_update_guidance_state_writes_jsonb():
    from memory.room_store import update_guidance_state

    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 1")

    pool = _make_pool_mock(conn)
    state = {"fsm_state": "waiting_user", "current_step_id": "step-2"}
    with patch("memory.room_store.get_pool", AsyncMock(return_value=pool)):
        ok = await update_guidance_state("room-PC017-c1", state)

    assert ok is True
    call = conn.execute.await_args_list[0]
    assert call.args[1] == "room-PC017-c1"
    assert json.loads(call.args[2]) == state


@pytest.mark.asyncio
async def test_update_guidance_state_rejects_bad_input():
    from memory.room_store import update_guidance_state
    assert await update_guidance_state("", {"x": 1}) is False
    assert await update_guidance_state("room-x", None) is False  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_clear_guidance_state_sets_null():
    from memory.room_store import clear_guidance_state

    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 1")

    pool = _make_pool_mock(conn)
    with patch("memory.room_store.get_pool", AsyncMock(return_value=pool)):
        ok = await clear_guidance_state("room-PC017-c1")

    assert ok is True
    sql = conn.execute.await_args_list[0].args[0]
    assert "guidance_state  = NULL" in sql.replace("\n", " ") or "guidance_state = NULL" in sql.replace("\n", " ")


@pytest.mark.asyncio
async def test_clear_guidance_state_returns_false_when_no_match():
    from memory.room_store import clear_guidance_state

    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 0")  # 没匹配到任何行

    pool = _make_pool_mock(conn)
    with patch("memory.room_store.get_pool", AsyncMock(return_value=pool)):
        ok = await clear_guidance_state("room-missing")

    assert ok is False


# ── livekit_state ─────────────────────────────────

@pytest.mark.asyncio
async def test_update_and_clear_livekit_state():
    from memory.room_store import update_livekit_state, clear_livekit_state

    conn = MagicMock()
    conn.execute = AsyncMock(return_value="UPDATE 1")
    pool = _make_pool_mock(conn)

    lk = {
        "lk_room_name": "room-PC017-c1",
        "agent_identity": "agent-moii",
        "joined_at": "2026-04-22T03:20:00Z",
    }
    with patch("memory.room_store.get_pool", AsyncMock(return_value=pool)):
        assert await update_livekit_state("room-PC017-c1", lk) is True
        assert await clear_livekit_state("room-PC017-c1") is True

    assert conn.execute.await_count == 2
    first = conn.execute.await_args_list[0]
    assert json.loads(first.args[2]) == lk
    second_sql = conn.execute.await_args_list[1].args[0]
    assert "livekit_state" in second_sql and "NULL" in second_sql


# ── 孤儿扫描 ──────────────────────────────────────

@pytest.mark.asyncio
async def test_find_orphan_guidance_rooms_returns_parsed_rows():
    from memory.room_store import find_orphan_guidance_rooms

    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[
        {"session_id": 1, "room_id": "room-a", "paper_id": "u1",
         "guidance_state": '{"fsm_state":"waiting_user"}',
         "room_updated_at": None},
        {"session_id": 2, "room_id": "room-b", "paper_id": "u2",
         "guidance_state": '{"fsm_state":"escalating"}',
         "room_updated_at": None},
    ])

    pool = _make_pool_mock(conn)
    with patch("memory.room_store.get_pool", AsyncMock(return_value=pool)):
        orphans = await find_orphan_guidance_rooms(max_idle_sec=300)

    assert len(orphans) == 2
    assert orphans[0]["guidance_state"] == {"fsm_state": "waiting_user"}
    assert orphans[1]["room_id"] == "room-b"
    # 参数带进 SQL
    call = conn.fetch.await_args_list[0]
    assert call.args[1] == 300


@pytest.mark.asyncio
async def test_find_orphan_livekit_rooms_default_idle():
    from memory.room_store import find_orphan_livekit_rooms

    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[])

    pool = _make_pool_mock(conn)
    with patch("memory.room_store.get_pool", AsyncMock(return_value=pool)):
        orphans = await find_orphan_livekit_rooms()  # 默认 600

    assert orphans == []
    assert conn.fetch.await_args_list[0].args[1] == 600
