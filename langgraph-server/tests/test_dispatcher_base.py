"""[F4 / #149] engine.dispatcher_base 通用 helper 直测。

bot8p 的 dispatcher 测试把这些 helper mock 掉了；这里直测它们本身的行为，
补 code review 2026-05-21 指出的覆盖缺口：
- _extract_history：提取最近 N 轮、去掉末尾当前 user 消息
- _run_agents_parallel：单个子 agent 抛异常不拖垮其余（return_exceptions 隔离）
- _decompose_intents：LLM 返非法 JSON → 兜底 clarify，不抛

运行：cd langgraph-server && python -m pytest tests/test_dispatcher_base.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from engine.dispatcher_base import (
    _decompose_intents,
    _extract_history,
    _run_agents_parallel,
)


# ── _extract_history ───────────────────────────────────────


def test_extract_history_drops_trailing_user_message():
    """末尾的当前 user 消息由 dispatcher 单独传，不进 history。"""
    msgs = [HumanMessage(content="问1"), AIMessage(content="答1"), HumanMessage(content="当前问")]
    assert _extract_history(msgs) == [("user", "问1"), ("assistant", "答1")]


def test_extract_history_caps_at_n():
    """只取最近 n 轮（去掉末尾 user 后）。"""
    msgs = [HumanMessage(content=str(i)) for i in range(10)]
    out = _extract_history(msgs, n=3)
    assert len(out) == 3
    # 末尾 "9" 是当前 user 被丢，取 6/7/8
    assert [c for _, c in out] == ["6", "7", "8"]


def test_extract_history_empty():
    assert _extract_history([]) == []


# ── _run_agents_parallel：异常隔离 ──────────────────────────


@pytest.mark.asyncio
async def test_run_agents_parallel_isolates_one_failure():
    """一个子 agent 抛异常 → 转成 error 信封，其余正常返回（不整体崩）。"""
    async def fake_skill(intent, sub_query, context, history=None):
        if intent == "boom":
            raise RuntimeError("upstream 500")
        return {"answer": f"ok:{intent}", "tool_calls": [], "success": True}

    sub_tasks = [
        {"intent": "revenue_query", "sub_query": "营收"},
        {"intent": "boom", "sub_query": "炸"},
        {"intent": "inventory_query", "sub_query": "库存"},
    ]
    with patch("engine.dispatcher_base.run_skill_agent", new=AsyncMock(side_effect=fake_skill)):
        results = await _run_agents_parallel(sub_tasks, context={})

    assert len(results) == 3
    by_intent = {r["intent"]: r for r in results}
    assert by_intent["revenue_query"]["result"]["success"] is True
    assert by_intent["inventory_query"]["result"]["success"] is True
    # 失败那条转成 error 信封、success=False，answer 含异常信息
    assert by_intent["error"]["result"]["success"] is False
    assert "upstream 500" in by_intent["error"]["result"]["answer"]


@pytest.mark.asyncio
async def test_run_agents_parallel_all_success():
    sub_tasks = [{"intent": "revenue_query", "sub_query": "a"},
                 {"intent": "knowledge", "sub_query": "b"}]
    mock = AsyncMock(return_value={"answer": "x", "tool_calls": [], "success": True})
    with patch("engine.dispatcher_base.run_skill_agent", new=mock):
        results = await _run_agents_parallel(sub_tasks, context={})
    assert all(r["result"]["success"] for r in results)
    assert {r["intent"] for r in results} == {"revenue_query", "knowledge"}


# ── _decompose_intents：兜底 ────────────────────────────────


@pytest.mark.asyncio
async def test_decompose_intents_fallback_on_bad_json():
    """LLM 返非法 JSON → 不抛，兜底单条 clarify。"""
    fake_resp = type("R", (), {"content": "这不是 JSON"})()
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
    with patch("core.llm.get_llm", new=AsyncMock(return_value=fake_llm)), \
         patch("engine.dispatcher_base.list_skills", return_value=["revenue_query", "knowledge"]):
        out = await _decompose_intents("乱七八糟")
    assert out == [{"intent": "clarify", "sub_query": "乱七八糟"}]


@pytest.mark.asyncio
async def test_decompose_intents_filters_unknown_intents():
    """只保留 ∈ list_skills() 的子意图；全非法 → 兜底 clarify。"""
    fake_resp = type("R", (), {
        "content": '[{"intent":"revenue_query","sub_query":"营收"},{"intent":"not_a_skill","sub_query":"x"}]'
    })()
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
    with patch("core.llm.get_llm", new=AsyncMock(return_value=fake_llm)), \
         patch("engine.dispatcher_base.list_skills", return_value=["revenue_query", "knowledge"]):
        out = await _decompose_intents("营收顺便别的")
    assert out == [{"intent": "revenue_query", "sub_query": "营收"}]
