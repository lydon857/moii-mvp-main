"""[F3 / 架构 v1.1 D11] graph.build_graph 参数注入单测。

验证：
- 默认 None: 用 engine.nodes.{intake,router} 现有节点（向后兼容）
- 传 router_fn / intake_fn: 用注入的节点
- 不再依赖 module-level globals（防 pytest matrix 跨 app 污染）

运行：
    cd langgraph-server
    python -m pytest tests/test_graph_param_injection.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest


def test_build_graph_default_uses_engine_nodes():
    """build_graph() 无参 → 用 engine.nodes.intake.intake_node + nodes.router.router_node"""
    from engine.graph import build_graph
    g = build_graph()
    # graph 已 add 4 个节点
    assert "intake" in g.nodes
    assert "router" in g.nodes
    assert "dispatcher" in g.nodes
    assert "aggregator" in g.nodes


def test_build_graph_injects_custom_router_fn():
    """传 router_fn → graph 用注入的而非默认"""
    from engine.graph import build_graph

    async def fake_router(state):
        return {"intent": "fake", "confidence": 1.0}

    g = build_graph(router_fn=fake_router)
    # 节点都在
    assert "intake" in g.nodes
    assert "router" in g.nodes
    # 编译后能用（不抛）
    compiled = g.compile()
    assert compiled is not None


def test_build_graph_injects_custom_intake_fn():
    """传 intake_fn → graph 用注入的"""
    from engine.graph import build_graph

    async def fake_intake(state):
        return {"site_id": "fake"}

    g = build_graph(intake_fn=fake_intake)
    assert "intake" in g.nodes
    compiled = g.compile()
    assert compiled is not None


def test_build_graph_both_custom():
    """同时注入 router + intake，moii / bot8p 独立"""
    from engine.graph import build_graph

    moii_intake = AsyncMock(return_value={"app": "moii"})
    moii_router = AsyncMock(return_value={"intent": "food", "confidence": 0.9})
    bot8p_intake = AsyncMock(return_value={"app": "bot8p"})
    bot8p_router = AsyncMock(return_value={"intent": "knowledge", "confidence": 0.9})

    g_moii = build_graph(router_fn=moii_router, intake_fn=moii_intake)
    g_bot8p = build_graph(router_fn=bot8p_router, intake_fn=bot8p_intake)

    # 两个 graph 都能 compile 各自独立
    cm = g_moii.compile()
    cb = g_bot8p.compile()
    assert cm is not cb


def test_build_graph_no_module_level_globals():
    """[D11] 删 module-level globals — build_graph 多次调用之间不能互相污染"""
    from engine import graph as g_mod

    # 不该有 set_router_node / set_intake_node / _custom_router_node 这种 globals
    assert not hasattr(g_mod, "set_router_node"), "D11 要求删除 set_router_node module-level globals"
    assert not hasattr(g_mod, "set_intake_node"), "D11 要求删除 set_intake_node module-level globals"
    assert not hasattr(g_mod, "_custom_router_node"), "D11 要求删除 _custom_router_node global"
    assert not hasattr(g_mod, "_custom_intake_node"), "D11 要求删除 _custom_intake_node global"


def test_compiled_graph_backward_compat():
    """全局 compiled_graph 单例仍 work（moii 路径向后兼容）"""
    from engine.graph import compiled_graph
    # _LazyGraph 代理：第一次属性访问会触发 build_graph().compile()
    # 不实际跑 ainvoke（依赖容器 + DB），只验证有 ainvoke 属性
    assert hasattr(compiled_graph, "ainvoke") or hasattr(compiled_graph, "invoke")


def test_build_graph_accepts_state_schema():
    """[Codex P2-6] build_graph 应接受 state_schema 参数，让 bot8p 用 Bot8pState
    而不被 MoiiState alias 限制（shop_id 等字段被 drop）"""
    from engine.graph import build_graph
    from core.state import Bot8pState, MoiiState

    # 默认 = MoiiState（F6/MOII-356 删 AgentState alias）
    g_default = build_graph()
    assert g_default is not None

    # bot8p 用 Bot8pState
    g_bot8p = build_graph(state_schema=Bot8pState)
    compiled = g_bot8p.compile()
    assert compiled is not None


def test_build_graph_schema_isolates_app_specific_fields():
    """moii / bot8p 用各自 schema 编译的 graph 互不干扰 — channels 隔离"""
    from engine.graph import build_graph
    from core.state import Bot8pState, MoiiState

    g_moii = build_graph(state_schema=MoiiState)
    g_bot8p = build_graph(state_schema=Bot8pState)
    c_moii = g_moii.compile()
    c_bot8p = g_bot8p.compile()
    # 两个 compiled graph 独立 instance
    assert c_moii is not c_bot8p


# ── 陈洪印 review #143 P1 #1: dispatcher_fn 注入 + bot8p 链路 ─


def test_build_graph_injects_custom_dispatcher_fn():
    """[P1 #1] dispatcher_fn 必须可注入 — bot8p 不能用 MOII dispatcher 丢字段"""
    from engine.graph import build_graph

    async def fake_dispatcher(state):
        return {"agent_results": [{"intent": "fake"}]}

    g = build_graph(dispatcher_fn=fake_dispatcher)
    assert "dispatcher" in g.nodes
    compiled = g.compile()
    assert compiled is not None


def test_build_graph_injects_custom_aggregator_fn():
    """aggregator_fn 也可注入（bot8p 加 audit hook 等场景）"""
    from engine.graph import build_graph

    async def fake_aggregator(state):
        return {"response": "fake"}

    g = build_graph(aggregator_fn=fake_aggregator)
    compiled = g.compile()
    assert compiled is not None


def test_build_graph_default_dispatcher_when_fn_none():
    """dispatcher_fn=None → fallback 到 engine.nodes.dispatcher.dispatcher_node"""
    from engine.graph import build_graph
    from engine.nodes.dispatcher import dispatcher_node

    # 不能直接对比节点（with_logging 包装会改），只验 compile 不抛
    g = build_graph()  # dispatcher_fn 默认 None
    compiled = g.compile()
    assert compiled is not None


@pytest.mark.asyncio
async def test_bot8p_linked_graph_preserves_app_specific_fields(monkeypatch):
    """[P1 #1 + P2 #3] bot8p 用 Bot8pState + 自定义 dispatcher 注入
    完整链路跑下来 shop_id / owner_id / bot8p_facts 不被 drop"""
    from engine.graph import build_graph
    from core.state import Bot8pState
    from langchain_core.messages import HumanMessage

    seen_state_keys: dict[str, list] = {}

    async def capturing_intake(state):
        seen_state_keys["intake_in"] = sorted(state.keys())
        return {"auth_level": "operator", "bot8p_facts": {"role": "operator"}}

    async def capturing_router(state):
        seen_state_keys["router_in"] = sorted(state.keys())
        # 在 router 节点验 bot8p 字段已落
        assert state.get("shop_id") == "S100"
        assert state.get("owner_id") == "u1"
        assert state.get("bot8p_facts") == {"role": "operator"}
        return {"intent": "revenue_query", "confidence": 0.9}

    async def capturing_dispatcher(state):
        seen_state_keys["dispatcher_in"] = sorted(state.keys())
        # bot8p 字段在 dispatcher 也必须看得到（不丢）
        assert state.get("shop_id") == "S100"
        assert state.get("owner_id") == "u1"
        assert state.get("bot8p_facts") == {"role": "operator"}
        return {"agent_results": [{"intent": "revenue_query", "result": {"answer": "ok"}}]}

    async def capturing_aggregator(state):
        seen_state_keys["aggregator_in"] = sorted(state.keys())
        return {"response": "fake"}

    g = build_graph(
        router_fn=capturing_router,
        intake_fn=capturing_intake,
        dispatcher_fn=capturing_dispatcher,
        aggregator_fn=capturing_aggregator,
        state_schema=Bot8pState,
    )
    compiled = g.compile()

    initial: Bot8pState = {
        "messages": [HumanMessage(content="今天营收多少")],
        "shop_id": "S100",
        "owner_id": "u1",
    }
    result = await compiled.ainvoke(initial)

    # 验证：4 个节点的 state 输入都含 bot8p 字段
    for node_key in ("router_in", "dispatcher_in", "aggregator_in"):
        keys = seen_state_keys.get(node_key, [])
        assert "shop_id" in keys, f"{node_key} missing shop_id（dispatcher 丢字段！）"
        assert "owner_id" in keys, f"{node_key} missing owner_id"
    # bot8p_facts 由 intake 注入，router 后开始可见
    for node_key in ("dispatcher_in", "aggregator_in"):
        keys = seen_state_keys.get(node_key, [])
        assert "bot8p_facts" in keys, f"{node_key} missing bot8p_facts"

    # final state 也含 bot8p 字段
    assert result.get("shop_id") == "S100"
    assert result.get("bot8p_facts") == {"role": "operator"}


@pytest.mark.asyncio
async def test_bot8p_schema_keeps_reused_session_fields(monkeypatch):
    """[#149] Bot8pState 必须保住 bot8p 复用的会话字段 site_id/paper_id/store_id —
    否则切 schema 后 audit 丢 store_id、agents/base 缓存 key 串店。"""
    from engine.graph import build_graph
    from core.state import Bot8pState
    from langchain_core.messages import HumanMessage

    seen: dict[str, list] = {}

    async def cap_dispatcher(state):
        seen["keys"] = sorted(state.keys())
        return {"agent_results": [{"intent": "x", "result": {"answer": "ok"}}]}

    g = build_graph(
        intake_fn=AsyncMock(return_value={}),
        router_fn=AsyncMock(return_value={"intent": "revenue_query", "confidence": 0.9}),
        dispatcher_fn=cap_dispatcher,
        aggregator_fn=AsyncMock(return_value={"response": "ok"}),
        state_schema=Bot8pState,
    )
    initial: Bot8pState = {
        "messages": [HumanMessage(content="今天营收")],
        "site_id": "STORE1",
        "paper_id": "manager",
        "store_id": "S100",
    }
    await g.compile().ainvoke(initial)
    for f in ("site_id", "paper_id", "store_id"):
        assert f in seen["keys"], f"Bot8pState 丢了复用字段 {f}（audit/缓存 key 会坏）"
