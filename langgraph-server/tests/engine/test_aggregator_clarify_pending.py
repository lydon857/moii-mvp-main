"""J6：aggregator_node 在 clarify 轮设 clarify_pending=True，其余轮设 False。"""
from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import HumanMessage


# 最小 state 构造器 —— aggregator 读 agent_results / input_modality / paper_id 等
def _state(intent: str) -> dict:
    return {
        "messages": [HumanMessage(content="test message")],
        "agent_results": [
            {
                "intent": intent,
                "result": {
                    "answer": "some answer",
                    "tool_calls": [],
                    "success": True,
                },
            }
        ],
        "input_modality": "text",
        "paper_id": "",
        "session_id": None,
        "site_id": "",
        "user_memory": "",
        "policy_id": "",
    }


def _patched() -> ExitStack:
    """进入时 patch 掉 aggregator 的副作用依赖，返回 ExitStack。

    每次调用都新建一组 patch 实例，避免复用同一 patch 对象被反复
    __enter__ 的脆弱写法。
    """
    es = ExitStack()
    es.enter_context(patch("engine.nodes.aggregator.post_process_pipeline",
                           new_callable=AsyncMock, return_value="some answer"))
    es.enter_context(patch("engine.nodes.aggregator.validate_food_answer",
                           return_value="some answer"))
    es.enter_context(patch("engine.nodes.aggregator.execute_tool",
                           new_callable=AsyncMock, return_value=None))
    return es


@pytest.mark.asyncio
async def test_clarify_pending_true_when_intent_is_clarify():
    """clarify 意图 → aggregator 输出 clarify_pending=True。"""
    from engine.nodes.aggregator import aggregator_node

    state = _state("clarify")
    with _patched():
        result = await aggregator_node(state)

    assert result.get("clarify_pending") is True, (
        f"intent='clarify' 时应为 clarify_pending=True，实际 {result.get('clarify_pending')!r}"
    )


@pytest.mark.asyncio
async def test_clarify_pending_false_when_intent_is_revenue_query():
    """非 clarify 意图 → aggregator 输出 clarify_pending=False。"""
    from engine.nodes.aggregator import aggregator_node

    state = _state("revenue_query")
    with _patched():
        result = await aggregator_node(state)

    assert result.get("clarify_pending") is False, (
        f"intent='revenue_query' 时应为 clarify_pending=False，实际 {result.get('clarify_pending')!r}"
    )


@pytest.mark.asyncio
async def test_clarify_pending_false_when_intent_is_faq():
    """faq 意图 → clarify_pending=False（典型单 agent 意图）。"""
    from engine.nodes.aggregator import aggregator_node

    state = _state("faq")
    with _patched():
        result = await aggregator_node(state)

    assert result.get("clarify_pending") is False


@pytest.mark.asyncio
async def test_clarify_pending_key_always_present():
    """无论什么意图，clarify_pending 这个 key 都必须出现在输出里。"""
    from engine.nodes.aggregator import aggregator_node

    for intent in ("clarify", "faq", "billing", "unknown"):
        state = _state(intent)
        with _patched():
            result = await aggregator_node(state)
        assert "clarify_pending" in result, (
            f"intent={intent!r} 时 aggregator 输出缺少 clarify_pending key"
        )
