"""[Q5/MOII-324] aggregator 消费 action_flow_message 字段单测。

验证 L4 action_flow → aggregator wiring：
- action_flow_node 写 state["action_flow_message"] 后，aggregator 末尾把它 append
  到 response，同时单独透传字段给前端。
- 未设置时不污染 response，不返单独字段。
- 跟现有 policy_id 透传逻辑共存（两个独立字段）。

详见 docs/architecture/moii/L4_action_device_adjust_RFC_v0.1_2026-05-25.md
"""

from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.fixture
def _patch_save_action():
    """绕过 memory.save_action 工具调用（不影响 wiring 验证）。"""
    with patch("engine.tool_registry.execute_tool", return_value={"success": True}):
        yield


def _base_state(action_flow_message: str | None = None) -> dict:
    state = {
        "intent": "food",
        "agent_results": [
            {
                "intent": "food",
                "result": {
                    "answer": "推荐可乐",
                    "tool_calls": [],
                    "success": True,
                },
            },
        ],
        "input_modality": "text",
        "messages": [],
    }
    if action_flow_message is not None:
        state["action_flow_message"] = action_flow_message
    return state


@pytest.mark.asyncio
async def test_action_flow_message_appended_to_response(_patch_save_action):
    """有 action_flow_message → 末尾 append '💡 ...' 到 response + 单独字段透传。"""
    from engine.nodes.aggregator import aggregator_node

    msg = "听起来你那边声音不太对？建议你试试调高桌宠音量"
    out = await aggregator_node(_base_state(action_flow_message=msg))

    assert "response" in out
    # response 含主回复 + 关怀消息（💡 emoji prefix）
    assert msg in out["response"]
    assert "💡" in out["response"]
    # 单独字段透传给前端
    assert out.get("action_flow_message") == msg


@pytest.mark.asyncio
async def test_no_action_flow_message_no_append(_patch_save_action):
    """无 action_flow_message → response 不含 💡，不返单独字段。"""
    from engine.nodes.aggregator import aggregator_node

    out = await aggregator_node(_base_state(action_flow_message=None))

    assert "response" in out
    assert "💡" not in out["response"]
    assert "action_flow_message" not in out


@pytest.mark.asyncio
async def test_empty_action_flow_message_no_append(_patch_save_action):
    """空字符串 action_flow_message 视为未设置 — 不污染 response。"""
    from engine.nodes.aggregator import aggregator_node

    out = await aggregator_node(_base_state(action_flow_message=""))

    assert "💡" not in out["response"]
    assert "action_flow_message" not in out


@pytest.mark.asyncio
async def test_action_flow_message_coexists_with_policy_id(_patch_save_action):
    """两个独立透传字段 — 设置 policy_id + action_flow_message 都应该出现在 out。"""
    from engine.nodes.aggregator import aggregator_node

    state = _base_state(action_flow_message="关怀文本")
    state["policy_id"] = "warm"
    out = await aggregator_node(state)

    assert out.get("policy_id") == "warm"
    assert out.get("action_flow_message") == "关怀文本"
    assert "关怀文本" in out["response"]
