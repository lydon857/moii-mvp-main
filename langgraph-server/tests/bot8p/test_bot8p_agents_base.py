"""bot8p.agents.base 单元测试。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.bot8p.agents.base import (
    _response_cache_key,
    _get_response_cache,
    _set_response_cache,
    _has_no_cache_tool,
    _inject_context,
    _NO_CACHE_TOOLS,
    _response_cache,
    RESPONSE_CACHE_TTL,
)


# ── _response_cache_key 纯函数测试 ──────────────────────────


class TestResponseCacheKey:
    def test_normalizes_whitespace_and_case(self):
        k1 = _response_cache_key("revenue_query", "  今天 营收  ", None)
        k2 = _response_cache_key("revenue_query", "今天营收", None)
        assert k1 == k2

    def test_strips_punctuation(self):
        k1 = _response_cache_key("revenue_query", "今天营收？", None)
        k2 = _response_cache_key("revenue_query", "今天营收", None)
        assert k1 == k2

    def test_different_intent_different_key(self):
        k1 = _response_cache_key("revenue_query", "营收", None)
        k2 = _response_cache_key("shift_report", "营收", None)
        assert k1 != k2

    def test_context_included(self):
        k1 = _response_cache_key("revenue_query", "营收", {"site_id": "s1", "paper_id": "p1"})
        k2 = _response_cache_key("revenue_query", "营收", {"site_id": "s2", "paper_id": "p1"})
        assert k1 != k2

    def test_none_query_handled(self):
        key = _response_cache_key("revenue_query", None, None)
        assert isinstance(key, str)

    def test_returns_md5_hex(self):
        key = _response_cache_key("test", "query", None)
        assert len(key) == 32
        int(key, 16)  # valid hex


# ── 缓存 TTL 测试 ───────────────────────────────────────────


class TestResponseCache:
    def setup_method(self):
        _response_cache.clear()

    def test_set_and_get(self):
        _set_response_cache("k1", {"answer": "hello"})
        result = _get_response_cache("k1")
        assert result == {"answer": "hello"}

    def test_expired_returns_none(self):
        _response_cache["k2"] = (time.monotonic() - 1, {"answer": "old"})
        result = _get_response_cache("k2")
        assert result is None
        assert "k2" not in _response_cache

    def test_missing_key_returns_none(self):
        assert _get_response_cache("nonexistent") is None

    def test_eviction_on_overflow(self):
        # 填入 201 个过期条目
        now = time.monotonic()
        for i in range(201):
            _response_cache[f"expired_{i}"] = (now - 1, {"i": i})
        _set_response_cache("new", {"fresh": True})
        # 过期的应被清理
        assert "new" in _response_cache


# ── _has_no_cache_tool 测试 ─────────────────────────────────


class TestHasNoCacheTool:
    def test_returns_true_for_no_cache_tool(self):
        calls = [{"tool": "manager.overview", "args": {}}]
        assert _has_no_cache_tool(calls) is True

    def test_returns_false_for_cacheable_tool(self):
        calls = [{"tool": "manager.revenue", "args": {}}]
        assert _has_no_cache_tool(calls) is False

    def test_empty_list(self):
        assert _has_no_cache_tool([]) is False

    def test_none_list(self):
        assert _has_no_cache_tool(None) is False

    def test_multiple_calls_mixed(self):
        calls = [
            {"tool": "manager.revenue", "args": {}},
            {"tool": "manager.shift", "args": {}},
        ]
        assert _has_no_cache_tool(calls) is True


# ── _inject_context 测试 ────────────────────────────────────


class TestInjectContext:
    def test_strips_site_id_for_manager(self):
        args = {"site_id": "s1", "range_type": "today"}
        _inject_context("manager.revenue", args, {"site_id": "s1"})
        assert "site_id" not in args

    def test_strips_site_id_for_goods(self):
        args = {"site_id": "s1"}
        _inject_context("goods.list", args, {"site_id": "s1"})
        assert "site_id" not in args

    def test_strips_site_id_for_order(self):
        args = {"site_id": "s1", "order_code": "OC001"}
        _inject_context("order.detail", args, {"site_id": "s1"})
        assert "site_id" not in args
        assert args["order_code"] == "OC001"

    def test_strips_site_id_for_config(self):
        args = {"site_id": "s1"}
        _inject_context("config.set_goods_price", args, {"site_id": "s1"})
        assert "site_id" not in args

    def test_no_strip_for_unknown_prefix(self):
        args = {"site_id": "s1"}
        _inject_context("knowledge.retrieve", args, {"site_id": "s1"})
        assert args["site_id"] == "s1"

    def test_no_context_noop(self):
        args = {"site_id": "s1"}
        _inject_context("manager.revenue", args, None)
        assert args["site_id"] == "s1"

    def test_empty_context_noop(self):
        args = {"site_id": "s1"}
        _inject_context("manager.revenue", args, {})
        assert args["site_id"] == "s1"


# ── run_react_agent 集成测试 ────────────────────────────────


class TestRunReactAgent:
    """集成测试：mock LLM + execute_tool，验证 ReAct 循环。"""

    @pytest.fixture(autouse=True)
    def _setup(self):
        _response_cache.clear()

    @pytest.mark.asyncio
    async def test_final_answer_first_round(self, mock_get_llm):
        """LLM 直接返回 final_answer，不调工具。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.return_value = MagicMock(
            content=json.dumps({"action": "final_answer", "answer": "今天营收500元"}),
            response_metadata={"usage": {"prompt_tokens": 10, "completion_tokens": 5}},
            model="test-model",
        )
        with patch("engine.skill_loader.load_skill_config", return_value={}):
            result = await run_react_agent("system", "今天营收多少", [], intent="revenue_query")
        assert result["success"] is True
        assert result["answer"] == "今天营收500元"
        assert result["tool_calls"] == []

    @pytest.mark.asyncio
    async def test_tool_call_then_final(self, mock_get_llm, mock_execute_tool):
        """LLM 先调工具，再返回 final_answer。"""
        from apps.bot8p.agents.base import run_react_agent

        tool_result = {"success": True, "data": {"sales": 500}}
        mock_execute_tool.return_value = tool_result

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.side_effect = [
            MagicMock(
                content=json.dumps({
                    "thought": "查营收",
                    "action": "tool_call",
                    "tool": "manager.revenue",
                    "args": {"range_type": "today"},
                }),
                response_metadata={"usage": {}},
                model="test",
            ),
            MagicMock(
                content=json.dumps({"action": "final_answer", "answer": "今天营收500元"}),
                response_metadata={"usage": {}},
                model="test",
            ),
        ]

        tools = [{"name": "manager.revenue", "description": "营收查询", "params": ["range_type"]}]
        with patch("engine.skill_loader.load_skill_config", return_value={}):
            result = await run_react_agent("system", "今天营收", tools, intent="revenue_query")

        assert result["success"] is True
        assert len(result["tool_calls"]) == 1
        assert result["tool_calls"][0]["tool"] == "manager.revenue"

    @pytest.mark.asyncio
    async def test_parallel_tool_calls(self, mock_get_llm, mock_execute_tool):
        """LLM 返回 parallel_tool_calls，两个工具并行执行。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_execute_tool.return_value = {"success": True, "data": {}}

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.side_effect = [
            MagicMock(
                content=json.dumps({
                    "thought": "并行查",
                    "action": "parallel_tool_calls",
                    "calls": [
                        {"tool": "manager.revenue", "args": {}},
                        {"tool": "manager.shift", "args": {}},
                    ],
                }),
                response_metadata={"usage": {}},
                model="test",
            ),
            MagicMock(
                content=json.dumps({"action": "final_answer", "answer": "并行结果"}),
                response_metadata={"usage": {}},
                model="test",
            ),
        ]

        tools = [
            {"name": "manager.revenue", "description": "营收", "params": []},
            {"name": "manager.shift", "description": "交班", "params": []},
        ]
        with patch("engine.skill_loader.load_skill_config", return_value={}):
            result = await run_react_agent("system", "查数据", tools, intent="revenue_query")

        assert result["success"] is True
        assert len(result["tool_calls"]) == 2

    @pytest.mark.asyncio
    async def test_tool_call_threads_intent_and_app(self, mock_get_llm):
        """F5：单调工具时 execute_tool 须收到 intent + app="bot8p"（否则白名单误拦）。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.side_effect = [
            MagicMock(
                content=json.dumps({
                    "action": "tool_call", "tool": "order.list", "args": {},
                }),
                response_metadata={"usage": {}}, model="test",
            ),
            MagicMock(
                content=json.dumps({"action": "final_answer", "answer": "好的"}),
                response_metadata={"usage": {}}, model="test",
            ),
        ]
        tools = [{"name": "order.list", "description": "订单", "params": []}]
        mock_exec = AsyncMock(return_value={"success": True, "data": {}})
        with (
            patch("engine.skill_loader.load_skill_config", return_value={}),
            patch("apps.bot8p.agents.base.execute_tool", mock_exec),
        ):
            await run_react_agent("system", "查订单", tools, intent="order_query")

        mock_exec.assert_awaited_once_with(
            "order.list", {}, intent="order_query", app="bot8p"
        )

    @pytest.mark.asyncio
    async def test_empty_intent_normalized_to_none(self, mock_get_llm):
        """F5：intent="" 须归一成 None → legacy/internal 放行路径（与改造前一致）。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.side_effect = [
            MagicMock(
                content=json.dumps({
                    "action": "tool_call", "tool": "manager.revenue", "args": {},
                }),
                response_metadata={"usage": {}}, model="test",
            ),
            MagicMock(
                content=json.dumps({"action": "final_answer", "answer": "好的"}),
                response_metadata={"usage": {}}, model="test",
            ),
        ]
        tools = [{"name": "manager.revenue", "description": "营收", "params": []}]
        mock_exec = AsyncMock(return_value={"success": True, "data": {}})
        with (
            patch("engine.skill_loader.load_skill_config", return_value={}),
            patch("apps.bot8p.agents.base.execute_tool", mock_exec),
        ):
            await run_react_agent("system", "查营收", tools)  # intent 默认 ""

        mock_exec.assert_awaited_once_with(
            "manager.revenue", {}, intent=None, app="bot8p"
        )

    @pytest.mark.asyncio
    async def test_parallel_calls_thread_intent_and_app(self, mock_get_llm):
        """F5：并行调用每个 execute_tool 都须带 intent + app="bot8p"。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.side_effect = [
            MagicMock(
                content=json.dumps({
                    "action": "parallel_tool_calls",
                    "calls": [
                        {"tool": "manager.revenue", "args": {}},
                        {"tool": "manager.shift", "args": {}},
                    ],
                }),
                response_metadata={"usage": {}}, model="test",
            ),
            MagicMock(
                content=json.dumps({"action": "final_answer", "answer": "好的"}),
                response_metadata={"usage": {}}, model="test",
            ),
        ]
        tools = [
            {"name": "manager.revenue", "description": "营收", "params": []},
            {"name": "manager.shift", "description": "交班", "params": []},
        ]
        mock_exec = AsyncMock(return_value={"success": True, "data": {}})
        with (
            patch("engine.skill_loader.load_skill_config", return_value={}),
            patch("apps.bot8p.agents.base.execute_tool", mock_exec),
        ):
            await run_react_agent("system", "查数据", tools, intent="revenue_query")

        for call in mock_exec.await_args_list:
            assert call.kwargs == {"intent": "revenue_query", "app": "bot8p"}
        assert mock_exec.await_count == 2

    @pytest.mark.asyncio
    async def test_unknown_tool_appends_correction(self, mock_get_llm, mock_execute_tool):
        """LLM 调了不存在的工具，系统追加纠正消息继续。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.side_effect = [
            MagicMock(
                content=json.dumps({
                    "action": "tool_call",
                    "tool": "nonexistent.tool",
                    "args": {},
                }),
                response_metadata={"usage": {}},
                model="test",
            ),
            MagicMock(
                content=json.dumps({"action": "final_answer", "answer": "纠正后回复"}),
                response_metadata={"usage": {}},
                model="test",
            ),
        ]

        tools = [{"name": "manager.revenue", "description": "营收", "params": []}]
        with patch("engine.skill_loader.load_skill_config", return_value={}):
            result = await run_react_agent("system", "查数据", tools)

        assert result["success"] is True
        assert result["tool_calls"] == []  # 未知工具不记录
        mock_execute_tool.assert_not_called()

    @pytest.mark.asyncio
    async def test_max_iterations_fallback(self, mock_get_llm, mock_execute_tool):
        """超出最大轮次后使用 fallback_message。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_execute_tool.return_value = {"success": True, "data": {}}
        # 每轮都调工具，不给 final_answer
        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.return_value = MagicMock(
            content=json.dumps({
                "action": "tool_call",
                "tool": "manager.revenue",
                "args": {},
            }),
            response_metadata={"usage": {}},
            model="test",
        )

        tools = [{"name": "manager.revenue", "description": "营收", "params": []}]
        with patch("engine.skill_loader.load_skill_config", return_value={"max_iterations": 2, "fallback_message": "测试兜底"}):
            result = await run_react_agent("system", "查数据", tools, intent="revenue_query")

        # 超轮后如果有成功的工具结果会尝试兜底轮，这里最后一条 mock 仍是 tool_call
        # 所以最终走 fallback_message
        assert result["success"] is False
        assert result["answer"] == "测试兜底"

    @pytest.mark.asyncio
    async def test_json_parse_failure_returns_raw(self, mock_get_llm):
        """LLM 输出非法 JSON，直接返回原始文本。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.return_value = MagicMock(
            content="这不是JSON，是自然语言回复",
            response_metadata={"usage": {}},
            model="test",
        )

        with patch("engine.skill_loader.load_skill_config", return_value={}):
            result = await run_react_agent("system", "你好", [])

        assert result["success"] is True
        assert result["answer"] == "这不是JSON，是自然语言回复"

    @pytest.mark.asyncio
    async def test_cache_hit_skips_llm(self, mock_get_llm):
        """缓存命中时直接返回，不调用 LLM。"""
        from apps.bot8p.agents.base import run_react_agent

        cache_key = _response_cache_key("revenue_query", "今天营收", None)
        _set_response_cache(cache_key, {"answer": "缓存结果", "tool_calls": [], "success": True})

        mock_get_llm.ainvoke = AsyncMock()

        with patch("engine.skill_loader.load_skill_config", return_value={}):
            result = await run_react_agent("system", "今天营收", [], intent="revenue_query")

        assert result["answer"] == "缓存结果"
        mock_get_llm.ainvoke.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_cache_tool_not_cached(self, mock_get_llm):
        """使用 _NO_CACHE_TOOLS 工具的结果不进入缓存。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.return_value = MagicMock(
            content=json.dumps({"action": "final_answer", "answer": "实时数据"}),
            response_metadata={"usage": {}},
            model="test",
        )

        with patch("engine.skill_loader.load_skill_config", return_value={}):
            tools = [{"name": "manager.overview", "description": "实时概览", "params": []}]
            result = await run_react_agent("system", "当前上座", tools, intent="revenue_query")

        # result 中有 tool_calls 包含 no_cache 工具时不应缓存
        _response_cache.clear()
        # 但这个 case LLM 直接 final_answer 没有 tool_calls，所以正常缓存
        # 需要另一个角度：tool_call 用了 no_cache 工具后 final_answer
        mock_get_llm.ainvoke.side_effect = [
            MagicMock(
                content=json.dumps({
                    "action": "tool_call",
                    "tool": "manager.overview",
                    "args": {},
                }),
                response_metadata={"usage": {}},
                model="test",
            ),
            MagicMock(
                content=json.dumps({"action": "final_answer", "answer": "实时数据"}),
                response_metadata={"usage": {}},
                model="test",
            ),
        ]
        mock_execute_tool = AsyncMock(return_value={"success": True, "data": {}})
        with (
            patch("engine.skill_loader.load_skill_config", return_value={}),
            patch("apps.bot8p.agents.base.execute_tool", mock_execute_tool),
        ):
            result = await run_react_agent("system", "当前上座", tools, intent="revenue_query")

        cache_key = _response_cache_key("revenue_query", "当前上座", None)
        assert _get_response_cache(cache_key) is None

    @pytest.mark.asyncio
    async def test_stream_queue_receives_chars(self, mock_get_llm):
        """提供 stream_queue 时，final_answer 逐字写入队列。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_get_llm.ainvoke = AsyncMock()
        mock_get_llm.ainvoke.return_value = MagicMock(
            content=json.dumps({"action": "final_answer", "answer": "ABC"}),
            response_metadata={"usage": {}},
            model="test",
        )

        q: asyncio.Queue[str] = asyncio.Queue()
        with patch("engine.skill_loader.load_skill_config", return_value={}):
            await run_react_agent("system", "hi", [], stream_queue=q)

        chars = []
        while not q.empty():
            chars.append(await q.get())
        assert chars == ["A", "B", "C"]

    @pytest.mark.asyncio
    async def test_max_iterations_fallback_retry_succeeds(self):
        """超轮后 LLM 兜底轮成功 → success=True。"""
        from apps.bot8p.agents.base import run_react_agent

        tool_result = {"success": True, "data": {"sales": 500}}
        mock_execute_tool = AsyncMock(return_value=tool_result)

        # 前 N 轮都调工具，最后一轮兜底成功
        tool_call = MagicMock(
            content=json.dumps({"action": "tool_call", "tool": "manager.revenue", "args": {}}),
            response_metadata={"usage": {}},
            model="test",
        )
        final_answer = MagicMock(
            content=json.dumps({"action": "final_answer", "answer": "超轮兜底回复"}),
            response_metadata={"usage": {}},
            model="test",
        )
        mock_get_llm = MagicMock()
        mock_get_llm.ainvoke = AsyncMock(side_effect=[tool_call, tool_call, final_answer])

        tools = [{"name": "manager.revenue", "description": "营收", "params": []}]
        with (
            patch("engine.skill_loader.load_skill_config", return_value={"max_iterations": 2, "fallback_message": "兜底"}),
            patch("apps.bot8p.agents.base.get_llm", return_value=mock_get_llm),
            patch("apps.bot8p.agents.base.execute_tool", mock_execute_tool),
        ):
            result = await run_react_agent("system", "查营收", tools, intent="revenue_query")

        assert result["success"] is True
        assert result["answer"] == "超轮兜底回复"

    @pytest.mark.asyncio
    async def test_max_iterations_fallback_retry_fails(self):
        """超轮后 LLM 兜底轮也失败 → fallback_message。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_execute_tool = AsyncMock(return_value={"success": True, "data": {}})

        # 每轮都调工具，兜底轮也返回 tool_call（不是 final_answer）
        tool_call = MagicMock(
            content=json.dumps({"action": "tool_call", "tool": "manager.revenue", "args": {}}),
            response_metadata={"usage": {}},
            model="test",
        )
        mock_get_llm = MagicMock()
        mock_get_llm.ainvoke = AsyncMock(return_value=tool_call)

        tools = [{"name": "manager.revenue", "description": "营收", "params": []}]
        with (
            patch("engine.skill_loader.load_skill_config", return_value={"max_iterations": 2, "fallback_message": "测试兜底消息"}),
            patch("apps.bot8p.agents.base.get_llm", return_value=mock_get_llm),
            patch("apps.bot8p.agents.base.execute_tool", mock_execute_tool),
        ):
            result = await run_react_agent("system", "查营收", tools, intent="revenue_query")

        assert result["success"] is False
        assert result["answer"] == "测试兜底消息"

    @pytest.mark.asyncio
    async def test_stream_queue_with_tool_call_flow(self):
        """tool_call 后 final_answer 的字符也写入 stream_queue。"""
        from apps.bot8p.agents.base import run_react_agent

        tool_result = {"success": True, "data": {}}
        mock_execute_tool = AsyncMock(return_value=tool_result)

        mock_get_llm = MagicMock()
        mock_get_llm.ainvoke = AsyncMock(side_effect=[
            MagicMock(
                content=json.dumps({"action": "tool_call", "tool": "manager.revenue", "args": {}}),
                response_metadata={"usage": {}},
                model="test",
            ),
            MagicMock(
                content=json.dumps({"action": "final_answer", "answer": "XYZ"}),
                response_metadata={"usage": {}},
                model="test",
            ),
        ])

        tools = [{"name": "manager.revenue", "description": "营收", "params": []}]
        q: asyncio.Queue[str] = asyncio.Queue()
        with (
            patch("engine.skill_loader.load_skill_config", return_value={}),
            patch("apps.bot8p.agents.base.get_llm", return_value=mock_get_llm),
            patch("apps.bot8p.agents.base.execute_tool", mock_execute_tool),
        ):
            await run_react_agent("system", "查营收", tools, stream_queue=q)

        chars = []
        while not q.empty():
            chars.append(await q.get())
        assert chars == ["X", "Y", "Z"]

    @pytest.mark.asyncio
    async def test_parallel_calls_unknown_tool_skipped(self):
        """parallel_tool_calls 中未知工具被跳过，已知工具正常执行。"""
        from apps.bot8p.agents.base import run_react_agent

        mock_execute_tool = AsyncMock(return_value={"success": True, "data": {}})

        mock_get_llm = MagicMock()
        mock_get_llm.ainvoke = AsyncMock(side_effect=[
            MagicMock(
                content=json.dumps({
                    "action": "parallel_tool_calls",
                    "calls": [
                        {"tool": "manager.revenue", "args": {}},
                        {"tool": "nonexistent.tool", "args": {}},
                    ],
                }),
                response_metadata={"usage": {}},
                model="test",
            ),
            MagicMock(
                content=json.dumps({"action": "final_answer", "answer": "done"}),
                response_metadata={"usage": {}},
                model="test",
            ),
        ])

        tools = [{"name": "manager.revenue", "description": "营收", "params": []}]
        with (
            patch("engine.skill_loader.load_skill_config", return_value={}),
            patch("apps.bot8p.agents.base.get_llm", return_value=mock_get_llm),
            patch("apps.bot8p.agents.base.execute_tool", mock_execute_tool),
        ):
            result = await run_react_agent("system", "查数据", tools)

        assert result["success"] is True
        assert len(result["tool_calls"]) == 1
        assert result["tool_calls"][0]["tool"] == "manager.revenue"
