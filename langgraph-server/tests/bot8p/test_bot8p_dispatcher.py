"""[F4 / #149] bot8p dispatcher（DispatcherBase + bot8p L3 注入）单测。

覆盖 review #149 P1.2 修复 + 4-agent review 暴露的正确性点：
- context_builder 保住店长侧字段 + 复用的 site_id/paper_id（不丢 → 不串店/不丢审计 store_id）
- knowledge/chitchat 是真 skill 必须 dispatch（不能当模板，reviewer 一致点）
- config_modify 走 blocked 模板、clarify 按 last_intent 取、multi 并行
- dispatch 只返 partial dict（不抢写 last_intent）
- auth_gate=None 时敏感 intent 仍放行（M1 未接操作员鉴权）
- auth_gate 启用时 multi 子意图重跑（防绕过）

运行：cd langgraph-server && python -m pytest tests/bot8p/test_bot8p_dispatcher.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from apps.bot8p.nodes.dispatcher import (
    BOT8P_DISPATCHER_CONFIG,
    bot8p_dispatcher_node,
    build_bot8p_context,
)
from engine.dispatcher_base import DispatcherBase, DispatcherConfig

_RESPONSES = {
    "config_modify_blocked": "改配置目前还没接通写接口，等接口上线后我再补上。",
    "clarify_default": "想看营收、班次、会员、商品、还是订单？",
    "clarify_by_intent": {"revenue_query": "看哪个时段？今天、本周、本月？"},
}


def _state(**kw) -> dict:
    base = {"messages": [], "intent": "", "auth_level": "unauth"}
    base.update(kw)
    return base


# ── context_builder（P1.2 核心）────────────────────────────


def test_context_builder_preserves_store_and_session_fields():
    state = _state(
        site_id="STORE1", paper_id="manager", shop_id="S100",
        store_id="S100", store_ids=["S100", "S101"], operator_id="op1",
        shop_facts={"k": "v"},
    )
    ctx = build_bot8p_context(state)
    # 店长侧字段（P1.2 修复点）
    assert ctx["shop_id"] == "S100"
    assert ctx["store_id"] == "S100"
    assert ctx["store_ids"] == ["S100", "S101"]
    assert ctx["operator_id"] == "op1"
    assert ctx["shop_facts"] == {"k": "v"}
    # 复用字段：审计 store_id + 缓存 key 依赖（丢了串店）
    assert ctx["site_id"] == "STORE1"
    assert ctx["paper_id"] == "manager"


def test_context_builder_omits_c_side_and_owner_id():
    """不塞 C 端字段，也不把 owner_id 暴露给 agent（安全 review）。"""
    state = _state(machine_id="PC1", user_memory="xxx", owner_id="boss1")
    ctx = build_bot8p_context(state)
    assert "machine_id" not in ctx
    assert "user_memory" not in ctx
    assert "owner_id" not in ctx


# ── dispatch 分支 ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_blocked_config_modify_returns_template_no_skill():
    with patch("engine.dispatcher_base.load_system_responses", return_value=_RESPONSES), \
         patch("engine.dispatcher_base.run_skill_agent", new=AsyncMock()) as mock_skill:
        out = await bot8p_dispatcher_node(_state(intent="config_modify"))
    mock_skill.assert_not_called()
    assert out["agent_results"][0]["result"]["answer"] == _RESPONSES["config_modify_blocked"]
    assert out["agent_results"][0]["result"]["success"] is True


@pytest.mark.asyncio
async def test_clarify_uses_clarify_by_intent():
    st = _state(intent="clarify", last_intent="revenue_query")
    with patch("engine.dispatcher_base.load_system_responses", return_value=_RESPONSES), \
         patch("engine.dispatcher_base.run_skill_agent", new=AsyncMock()) as mock_skill:
        out = await bot8p_dispatcher_node(st)
    mock_skill.assert_not_called()
    assert out["agent_results"][0]["result"]["answer"] == _RESPONSES["clarify_by_intent"]["revenue_query"]


@pytest.mark.asyncio
async def test_clarify_falls_back_to_default():
    st = _state(intent="clarify", last_intent="no_such_intent")
    with patch("engine.dispatcher_base.load_system_responses", return_value=_RESPONSES), \
         patch("engine.dispatcher_base.run_skill_agent", new=AsyncMock()):
        out = await bot8p_dispatcher_node(st)
    assert out["agent_results"][0]["result"]["answer"] == _RESPONSES["clarify_default"]


@pytest.mark.asyncio
async def test_single_skill_intent_dispatches_with_bot8p_context():
    from langchain_core.messages import HumanMessage
    st = _state(intent="revenue_query", shop_id="S100", site_id="STORE1",
                messages=[HumanMessage(content="今天营收")])
    mock_skill = AsyncMock(return_value={"answer": "营收 1000", "tool_calls": [], "success": True})
    with patch("engine.dispatcher_base.run_skill_agent", new=mock_skill):
        out = await bot8p_dispatcher_node(st)
    mock_skill.assert_awaited_once()
    call = mock_skill.await_args
    assert call.args[0] == "revenue_query"          # intent
    assert call.args[2]["shop_id"] == "S100"        # context 带店长字段
    assert call.args[2]["site_id"] == "STORE1"
    assert out["agent_results"][0]["intent"] == "revenue_query"


@pytest.mark.asyncio
async def test_knowledge_dispatches_not_template():
    """reviewer 一致点：knowledge 是 RAG skill（也是 router default_intent），必须走 agent。"""
    assert "knowledge" not in BOT8P_DISPATCHER_CONFIG.template_intents
    assert "chitchat" not in BOT8P_DISPATCHER_CONFIG.template_intents
    mock_skill = AsyncMock(return_value={"answer": "rag", "tool_calls": [], "success": True})
    with patch("engine.dispatcher_base.run_skill_agent", new=mock_skill):
        await bot8p_dispatcher_node(_state(intent="knowledge"))
    mock_skill.assert_awaited_once()
    assert mock_skill.await_args.args[0] == "knowledge"


@pytest.mark.asyncio
async def test_dispatch_returns_partial_dict_without_last_intent():
    """dispatcher 不抢写 last_intent（aggregator 才是 owner，含 transient 抑制）。"""
    mock_skill = AsyncMock(return_value={"answer": "x", "tool_calls": [], "success": True})
    with patch("engine.dispatcher_base.run_skill_agent", new=mock_skill):
        out = await bot8p_dispatcher_node(_state(intent="revenue_query"))
    assert set(out.keys()) == {"agent_results"}


@pytest.mark.asyncio
async def test_multi_decomposes_and_runs_parallel():
    sub = [{"intent": "revenue_query", "sub_query": "营收"},
           {"intent": "inventory_query", "sub_query": "库存"}]
    with patch("engine.dispatcher_base._decompose_intents", new=AsyncMock(return_value=sub)), \
         patch("engine.dispatcher_base._run_agents_parallel",
               new=AsyncMock(return_value=[{"intent": "revenue_query", "result": {"answer": "a"}},
                                           {"intent": "inventory_query", "result": {"answer": "b"}}])) as mock_par:
        out = await bot8p_dispatcher_node(_state(intent="multi"))
    mock_par.assert_awaited_once()
    assert len(out["agent_results"]) == 2


@pytest.mark.asyncio
async def test_auth_gate_none_lets_sensitive_intent_through():
    """M1 未接操作员鉴权：auth_gate=None，敏感 intent 不被拦（否则店长查不了任何数据）。"""
    assert BOT8P_DISPATCHER_CONFIG.auth_gate is None
    mock_skill = AsyncMock(return_value={"answer": "ok", "tool_calls": [], "success": True})
    with patch("engine.dispatcher_base.run_skill_agent", new=mock_skill):
        out = await bot8p_dispatcher_node(_state(intent="revenue_query", auth_level="unauth"))
    mock_skill.assert_awaited_once()
    assert out["agent_results"][0]["intent"] == "revenue_query"


# ── DispatcherBase 通用契约 ─────────────────────────────────


def test_invalid_app_raises():
    with pytest.raises(ValueError):
        DispatcherBase(DispatcherConfig(app="other", context_builder=lambda s: {}))


@pytest.mark.asyncio
async def test_auth_gate_regates_multi_sub_intents():
    """启用 auth_gate 时，multi 分解出的敏感子意图必须重跑 gate（防绕过，安全 review P1）。"""
    def gate(intent, auth_level, last_msg):
        return "请先登录" if intent == "revenue_query" and auth_level != "identified" else None

    cfg = DispatcherConfig(app="bot8p", context_builder=lambda s: {}, auth_gate=gate)
    node = DispatcherBase(cfg).dispatch
    sub = [{"intent": "revenue_query", "sub_query": "营收"},
           {"intent": "knowledge", "sub_query": "怎么核销"}]
    with patch("engine.dispatcher_base._decompose_intents", new=AsyncMock(return_value=sub)), \
         patch("engine.dispatcher_base.run_skill_agent",
               new=AsyncMock(return_value={"answer": "k", "tool_calls": [], "success": True})) as mock_skill:
        out = await node(_state(intent="multi", auth_level="unauth"))
    # revenue_query 被 gate 拦成模板，只有 knowledge 真跑
    answers = {r["intent"]: r["result"]["answer"] for r in out["agent_results"]}
    assert answers["revenue_query"] == "请先登录"
    assert mock_skill.await_count == 1  # 仅 knowledge
