"""bot8p.audit 单元测试。"""

from __future__ import annotations

import asyncio
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from apps.bot8p.audit import (
    _mask_phone,
    _mask_idcard,
    _scrub,
    _extract_tool_calls,
    _status_of,
    SKIP_INTENTS,
)


# ── 脱敏纯函数测试 ───────────────────────────────────────────


class TestMaskPhone:
    def test_basic(self):
        assert _mask_phone("13812345678") == "138****5678"

    def test_in_text(self):
        result = _mask_phone("手机13812345678号")
        assert "138****5678" in result

    def test_short_not_masked(self):
        assert _mask_phone("12345") == "12345"

    def test_multiple_phones(self):
        result = _mask_phone("13812345678和13900001111")
        assert "138****5678" in result
        assert "139****1111" in result


class TestMaskIdcard:
    def test_basic(self):
        assert _mask_idcard("110101199001011234") == "110101********1234"

    def test_with_x(self):
        assert _mask_idcard("11010119900101123X") == "110101********123X"


class TestScrub:
    def test_sensitive_keys(self):
        result = _scrub({"password": "secret", "phone": "13812345678"})
        assert result["password"] == "***"
        assert result["phone"] == "***"

    def test_phone_in_string_value(self):
        result = _scrub({"note": "call 13812345678"})
        assert "138****5678" in result["note"]

    def test_nested_dict(self):
        result = _scrub({"outer": {"inner": {"token": "abc123"}}})
        assert result["outer"]["inner"]["token"] == "***"

    def test_list_of_dicts(self):
        result = _scrub([{"password": "x"}, {"phone": "y"}])
        assert result[0]["password"] == "***"
        assert result[1]["phone"] == "***"

    def test_non_string_passthrough(self):
        result = _scrub({"count": 42, "flag": True, "rate": 3.14})
        assert result == {"count": 42, "flag": True, "rate": 3.14}


# ── _extract_tool_calls 纯函数测试 ────────────────────────────


class TestExtractToolCalls:
    def test_normal(self):
        state = {
            "agent_results": [
                {
                    "result": {
                        "tool_calls": [
                            {"tool": "manager.shift", "args": {}, "result": {"success": True}}
                        ]
                    }
                }
            ]
        }
        calls = _extract_tool_calls(state)
        assert len(calls) == 1
        assert calls[0]["tool"] == "manager.shift"

    def test_empty(self):
        assert _extract_tool_calls({}) == []
        assert _extract_tool_calls({"agent_results": []}) == []

    def test_missing_result(self):
        state = {"agent_results": [{"no_result": True}]}
        assert _extract_tool_calls(state) == []


class TestStatusOf:
    def test_failed(self):
        assert _status_of({"result": {"success": False}}) == "failed"

    def test_executed(self):
        assert _status_of({"result": {"success": True}}) == "executed"

    def test_no_result(self):
        assert _status_of({}) == "executed"


# ── log_tool_calls 集成测试 ──────────────────────────────────


class TestLogToolCalls:
    @pytest.mark.asyncio
    async def test_skips_greeting(self, mock_get_pool):
        from apps.bot8p.audit import log_tool_calls
        pool, conn = mock_get_pool
        await log_tool_calls("user1", "greeting", {"agent_results": []})
        conn.executemany.assert_not_called()

    @pytest.mark.asyncio
    async def test_skips_empty_calls(self, mock_get_pool):
        from apps.bot8p.audit import log_tool_calls
        pool, conn = mock_get_pool
        await log_tool_calls("user1", "report", {"agent_results": []})
        conn.executemany.assert_not_called()

    @pytest.mark.asyncio
    async def test_writes_rows(self, mock_get_pool):
        from apps.bot8p.audit import log_tool_calls
        pool, conn = mock_get_pool
        state = {
            "site_id": "s1",
            "agent_results": [
                {
                    "result": {
                        "tool_calls": [
                            {"tool": "manager.shift", "args": {"site_id": "s1"}, "result": {"success": True}}
                        ]
                    }
                }
            ]
        }
        await log_tool_calls("user1", "report", state)
        # F7 双写：moii + bot8p 各一次
        from apps.bot8p.audit import DUAL_WRITE_DBS
        assert conn.executemany.call_count == len(DUAL_WRITE_DBS)
        rows = conn.executemany.call_args[0][1]
        assert len(rows) == 1
        # tuple 顺序：(operator_id, store_id, request_id, intent, tool_name, params, result, status)
        op_id, store_id, rid, intent, tool_name = rows[0][:5]
        assert op_id == "user1"
        assert store_id == "s1"
        assert rid  # 非空（middleware 或兜底 uuid）
        assert intent == "report"
        assert tool_name == "manager.shift"

    @pytest.mark.asyncio
    async def test_store_id_fallback_when_missing(self, mock_get_pool):
        """P1（PR139 review）：site_id 缺失时 store_id 兜底 'unknown'，不写 NULL。"""
        from apps.bot8p.audit import log_tool_calls
        pool, conn = mock_get_pool
        state = {
            # 故意不放 site_id
            "agent_results": [
                {
                    "result": {
                        "tool_calls": [
                            {"tool": "manager.shift", "args": {}, "result": {"success": True}}
                        ]
                    }
                }
            ]
        }
        await log_tool_calls("user1", "report", state)
        from apps.bot8p.audit import DUAL_WRITE_DBS
        assert conn.executemany.call_count == len(DUAL_WRITE_DBS)
        rows = conn.executemany.call_args[0][1]
        # store_id 必须非空 — bot8p 库 NOT NULL，moii 库虽 nullable 但 reconcile 不能塌
        assert rows[0][1] == "unknown"

    @pytest.mark.asyncio
    async def test_request_id_fallback_when_no_middleware(self, mock_get_pool):
        """P1（PR139 review）：ContextVar 未设（如 fast_path 在 middleware 之外）兜底生成 uuid，不写 NULL。"""
        from apps.bot8p.audit import log_tool_calls
        from core.request_id import _current_rid

        pool, conn = mock_get_pool

        # 模拟 ContextVar 默认态 "-"
        token = _current_rid.set("-")
        try:
            state = {
                "site_id": "s1",
                "agent_results": [
                    {"result": {"tool_calls": [{"tool": "x", "args": {}, "result": {}}]}}
                ],
            }
            await log_tool_calls("u", "report", state)
        finally:
            _current_rid.reset(token)

        rows = conn.executemany.call_args[0][1]
        rid = rows[0][2]
        assert rid and rid != "-"
        # 兜底是 uuid.uuid4().hex[:16]，长度 16
        assert len(rid) == 16

    @pytest.mark.asyncio
    async def test_exception_swallowed(self, mock_get_pool):
        from apps.bot8p.audit import log_tool_calls
        pool, conn = mock_get_pool
        conn.executemany.side_effect = Exception("DB down")
        state = {
            "agent_results": [
                {"result": {"tool_calls": [{"tool": "x", "args": {}, "result": {"success": True}}]}}
            ]
        }
        await log_tool_calls("user1", "report", state)

    @pytest.mark.asyncio
    async def test_created_at_shared_across_both_dbs(self):
        """P1（PR158 review）：created_at 在应用层生成一次，双写两库用同一值。

        修复前两库各走自己的 NOW()（moii 写入 SQL 的 NOW()、bot8p 库列 DEFAULT
        NOW()），同一条审计若卡在整点边界会被 reconcile 的小时窗口
        (`WHERE created_at >= $1 AND created_at < $2`) 切开 —— moii 落上一小时、
        bot8p 落下一小时，两个窗口都误报 missing。固定同一 app 层时间值即可消除。
        """
        from datetime import datetime, timezone
        from apps.bot8p.audit import log_tool_calls

        captured: dict[str, list] = {}

        def _make_pool(db: str):
            conn = AsyncMock()

            async def _em(_sql, rows):
                captured[db] = rows
            conn.executemany.side_effect = _em

            class _Acquire:
                async def __aenter__(self):
                    return conn
                async def __aexit__(self, *a):
                    return False

            pool = MagicMock()
            pool.acquire.side_effect = lambda: _Acquire()
            return pool

        async def _fake_dual(target_db):
            return _make_pool(target_db)

        state = {
            "site_id": "s1",
            "agent_results": [
                {"result": {"tool_calls": [{"tool": "manager.shift", "args": {}, "result": {"success": True}}]}}
            ],
        }
        with patch("apps.bot8p.audit.get_pool_for_dual_write", side_effect=_fake_dual):
            await log_tool_calls("u", "report", state)

        assert set(captured) == {"moii", "bot8p"}
        # created_at 是 tuple 第 9 个字段（index 8）；两库必须拿到同一时间值
        moii_ts = captured["moii"][0][8]
        bot8p_ts = captured["bot8p"][0][8]
        assert moii_ts == bot8p_ts, "双写两库 created_at 必须一致，否则可能被小时窗口切开"
        # 必须是 app 生成的 tz-aware datetime（不是依赖 SQL NOW()）
        assert isinstance(moii_ts, datetime)
        assert moii_ts.tzinfo is not None

    @pytest.mark.asyncio
    async def test_all_dbs_fail_logs_error(self):
        """P2（PR158 review）：两库全写失败时打 error 日志，不静默。

        _write_rows 就地吞掉每库异常 → 全失败也不会抛到 log_tool_calls 外层；
        故必须在 _write_rows 内统计成功库数，success_count==0 单独 error 告警。
        """
        from apps.bot8p.audit import log_tool_calls

        def _make_failing_pool(db: str):
            conn = AsyncMock()
            conn.executemany.side_effect = Exception(f"{db} down")

            class _Acquire:
                async def __aenter__(self):
                    return conn
                async def __aexit__(self, *a):
                    return False

            pool = MagicMock()
            pool.acquire.side_effect = lambda: _Acquire()
            return pool

        async def _fake_dual(target_db):
            return _make_failing_pool(target_db)

        state = {
            "site_id": "s1",
            "agent_results": [
                {"result": {"tool_calls": [{"tool": "manager.shift", "args": {}, "result": {"success": True}}]}}
            ],
        }
        with patch("apps.bot8p.audit.get_pool_for_dual_write", side_effect=_fake_dual):
            with patch("apps.bot8p.audit.logger") as mock_logger:
                await log_tool_calls("u", "report", state)

        # 两库各一条 exception 日志 + 一条全失败 error
        assert mock_logger.error.called, "两库全失败必须打 error 日志"

    @pytest.mark.asyncio
    async def test_dual_write_partial_failure_isolated(self):
        """F7 核心不变量：一库写失败不连累另一库（双跑就是要抓"一边成功一边没"）。

        moii 库写抛异常 → 仍必须尝试并完成 bot8p 库写；reconcile 后续会把
        这条"moii 缺失"标成 missing_in_old/new，正是要监控的目标。
        """
        from unittest.mock import AsyncMock, MagicMock, patch
        from apps.bot8p.audit import log_tool_calls

        calls: list[str] = []

        def _make_pool(db: str):
            conn = AsyncMock()

            async def _em(*a, **k):
                calls.append(db)
                if db == "moii":
                    raise Exception("moii down")
            conn.executemany.side_effect = _em

            class _Acquire:
                async def __aenter__(self):
                    return conn
                async def __aexit__(self, *a):
                    return False

            pool = MagicMock()
            pool.acquire.side_effect = lambda: _Acquire()
            return pool

        async def _fake_dual(target_db):
            return _make_pool(target_db)

        state = {
            "site_id": "s1",
            "agent_results": [
                {"result": {"tool_calls": [{"tool": "manager.shift", "args": {}, "result": {"success": True}}]}}
            ],
        }
        with patch("apps.bot8p.audit.get_pool_for_dual_write", side_effect=_fake_dual):
            await log_tool_calls("u", "report", state)

        # 两库都被尝试写入，moii 失败被隔离吞掉，bot8p 仍成功
        assert "moii" in calls and "bot8p" in calls


# ── schedule_audit 测试 ──────────────────────────────────────


class TestScheduleAudit:
    @pytest.mark.asyncio
    async def test_creates_task(self):
        from apps.bot8p.audit import schedule_audit

        def _fake_create_task(coro):
            # 关闭传入的 coroutine，避免触发 "coroutine was never awaited" 警告
            coro.close()
            return MagicMock()

        with patch("apps.bot8p.audit.asyncio.create_task", side_effect=_fake_create_task) as mock_ct:
            schedule_audit("user1", "report", {})
            mock_ct.assert_called_once()

    def test_no_loop_handled(self):
        from apps.bot8p.audit import schedule_audit

        def _raise_no_loop(coro):
            coro.close()
            raise RuntimeError("no loop")

        with patch("apps.bot8p.audit.asyncio.create_task", side_effect=_raise_no_loop):
            schedule_audit("user1", "report", {})
