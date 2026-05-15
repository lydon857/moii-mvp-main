"""#425 aggregator 透传 policy_id 到响应元数据测试。

只测 aggregator_node 返回字典里 policy_id 字段的传递语义，不跑整条链路。
"""

from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.fixture
def _patch_save_action():
    """绕过 memory.save_action 工具调用（不影响响应字段验证）。"""
    with patch("engine.tool_registry.execute_tool", return_value={"success": True}):
        yield


def _base_state(policy_id: str | None = None) -> dict:
    state = {
        "intent": "food",
        "agent_results": [
            {"intent": "food", "result": {"answer": "推荐可乐", "tool_calls": [], "success": True}},
        ],
        "input_modality": "text",
        "messages": [],
    }
    if policy_id is not None:
        state["policy_id"] = policy_id
    return state


@pytest.mark.asyncio
async def test_aggregator_includes_policy_id_when_set(_patch_save_action):
    from engine.nodes.aggregator import aggregator_node

    out = await aggregator_node(_base_state(policy_id="warm"))
    assert out.get("policy_id") == "warm"
    assert "response" in out


@pytest.mark.asyncio
async def test_aggregator_omits_policy_id_when_absent(_patch_save_action):
    from engine.nodes.aggregator import aggregator_node

    out = await aggregator_node(_base_state(policy_id=None))
    assert "policy_id" not in out
    assert "response" in out


@pytest.mark.asyncio
async def test_aggregator_omits_policy_id_when_empty_string(_patch_save_action):
    """空字符串 policy_id 视为未设置 — 不透传。"""
    from engine.nodes.aggregator import aggregator_node

    out = await aggregator_node(_base_state(policy_id=""))
    assert "policy_id" not in out
