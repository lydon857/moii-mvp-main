"""Issue #50 — save_unresolved_question 单测

运行：
    cd langgraph-server
    python -m pytest tests/test_unresolved.py -v
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from memory.unresolved_store import save_unresolved_question, should_capture  # noqa: E402


# ── should_capture：纯函数单测 ─────────────────────────────

def test_should_capture_out_of_scope():
    assert should_capture("out_of_scope", {"answer": "whatever"}) == "out_of_scope"


def test_should_capture_empty_answer():
    assert should_capture("faq", {"answer": ""}) == "empty_answer"
    assert should_capture("faq", None) == "empty_answer"


def test_should_capture_tools_all_failed_nested_success():
    """tool_calls[i].result.success == False 才算失败，顶层 success 不管用。"""
    result = {
        "answer": "工具都炸了",
        "tool_calls": [
            {"tool": "food.list", "args": {}, "result": {"success": False}},
            {"tool": "food.detail", "args": {}, "result": {"success": False}},
        ],
    }
    assert should_capture("food", result) == "tools_all_failed"


def test_should_capture_tools_partial_success():
    result = {
        "answer": "一半成功",
        "tool_calls": [
            {"tool": "a", "args": {}, "result": {"success": True}},
            {"tool": "b", "args": {}, "result": {"success": False}},
        ],
    }
    # 部分成功不应触发 tools_all_failed
    assert should_capture("food", result) != "tools_all_failed"


def test_should_capture_dont_know_phrase():
    assert should_capture("faq", {"answer": "抱歉我不太清楚"}) == "dont_know_phrase"


def test_should_capture_normal_returns_none():
    result = {
        "answer": "你余额38元",
        "tool_calls": [{"tool": "billing.balance", "args": {}, "result": {"success": True, "data": {}}}],
    }
    assert should_capture("billing", result) is None


def _fake_pool(new_id: int = 123):
    """构造一个返回固定 id 的假 pool + conn 上下文。"""
    conn = MagicMock()
    conn.fetchval = AsyncMock(return_value=new_id)

    acquire_ctx = MagicMock()
    acquire_ctx.__aenter__ = AsyncMock(return_value=conn)
    acquire_ctx.__aexit__ = AsyncMock(return_value=None)

    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire_ctx)
    return pool, conn


@pytest.mark.asyncio
async def test_save_basic():
    """完整字段写入，返回新 id"""
    pool, conn = _fake_pool(new_id=42)

    with patch("memory.unresolved_store.get_pool", AsyncMock(return_value=pool)):
        new_id = await save_unresolved_question(
            site_id="store_A",
            paper_id="u1",
            conversation_id="c1",
            question="今天天气怎么样",
            intent="out_of_scope",
            agent_name="out_of_scope",
            trigger_reason="out_of_scope",
            agent_response="这个超出我的能力范围了",
            tool_calls=None,
        )

    assert new_id == 42
    # 参数顺序：paper_id, site_id, conversation_id, question, intent, agent_name, trigger_reason, agent_response, tool_calls
    args = conn.fetchval.await_args.args
    assert args[1:] == (
        "u1", "store_A", "c1", "今天天气怎么样",
        "out_of_scope", "out_of_scope", "out_of_scope",
        "这个超出我的能力范围了", None,
    )


@pytest.mark.asyncio
async def test_save_minimal():
    """只传必填字段，可空字段写入 NULL"""
    pool, conn = _fake_pool(new_id=1)

    with patch("memory.unresolved_store.get_pool", AsyncMock(return_value=pool)):
        new_id = await save_unresolved_question(
            site_id="store_B",
            question="  你们家营业到几点？  ",  # 注意首尾空白会被 strip
            trigger_reason="dont_know_phrase",
        )

    assert new_id == 1
    args = conn.fetchval.await_args.args
    # paper_id / conversation_id / intent / agent_name / agent_response / tool_calls 都应是 None
    assert args[1] is None              # paper_id
    assert args[2] == "store_B"
    assert args[3] is None              # conversation_id
    assert args[4] == "你们家营业到几点？"  # question strip 后
    assert args[5] is None              # intent
    assert args[6] is None              # agent_name
    assert args[7] == "dont_know_phrase"
    assert args[8] is None              # agent_response
    assert args[9] is None              # tool_calls


@pytest.mark.asyncio
async def test_site_id_required():
    """空 site_id 直接抛 ValueError，不访问 DB"""
    with patch("memory.unresolved_store.get_pool", AsyncMock()) as m:
        with pytest.raises(ValueError, match="site_id"):
            await save_unresolved_question(
                site_id="",
                question="test",
                trigger_reason="empty_answer",
            )
        m.assert_not_called()


@pytest.mark.asyncio
async def test_question_required():
    """空白 question 抛 ValueError"""
    with pytest.raises(ValueError, match="question"):
        await save_unresolved_question(
            site_id="store_A",
            question="   ",
            trigger_reason="empty_answer",
        )


@pytest.mark.asyncio
async def test_trigger_reason_required():
    """空 trigger_reason 抛 ValueError"""
    with pytest.raises(ValueError, match="trigger_reason"):
        await save_unresolved_question(
            site_id="store_A",
            question="test",
            trigger_reason="",
        )


@pytest.mark.asyncio
async def test_tool_calls_jsonb_roundtrip():
    """list[dict] 以 JSON 字符串传给 asyncpg（::jsonb 侧转换），结构应保留"""
    pool, conn = _fake_pool(new_id=7)
    tool_calls = [
        {"tool": "food.list", "success": False, "error": "upstream 500"},
        {"tool": "memory.get", "success": False, "error": "timeout"},
    ]

    with patch("memory.unresolved_store.get_pool", AsyncMock(return_value=pool)):
        await save_unresolved_question(
            site_id="store_A",
            question="有什么吃的",
            trigger_reason="tools_all_failed",
            tool_calls=tool_calls,
        )

    args = conn.fetchval.await_args.args
    # args[9] 是 tool_calls 的 JSON 字符串
    assert json.loads(args[9]) == tool_calls
