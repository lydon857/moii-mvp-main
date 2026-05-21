"""[Q1 / L4 动作流] action_flow 节点 + ActionDef 抽象单测。

覆盖：
- ActionDef 字段契约（name + trigger + execute）
- register_action: 注册 / 同名拒绝 / 类型校验
- action_flow_node:
  - 空 registry → 返 {}（noop，moii 现路径不破）
  - trigger=True → 调 execute，返 update
  - trigger=False → 跳过
  - 多 action 按注册顺序，第一个命中胜出
  - trigger/execute 抛异常 → 静默吞掉

运行：
    cd langgraph-server
    python -m pytest tests/test_action_flow.py -v
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _reset_action_registry():
    """每个测试前清空 registry"""
    from engine.action_flow import clear_registry
    clear_registry()
    yield
    clear_registry()


# ── ActionDef 字段契约 ───────────────────────────────


def test_action_def_requires_3_fields():
    """ActionDef = (name, trigger, execute) 3 字段"""
    from engine.action_flow import ActionDef

    async def trig(state):
        return False

    async def exec_(state):
        return {}

    a = ActionDef(name="test_action", trigger=trig, execute=exec_)
    assert a.name == "test_action"
    assert a.trigger is trig
    assert a.execute is exec_


def test_action_def_is_frozen():
    """ActionDef 是 frozen dataclass，不可改字段"""
    from engine.action_flow import ActionDef
    import dataclasses

    async def trig(state):
        return False

    async def exec_(state):
        return {}

    a = ActionDef(name="x", trigger=trig, execute=exec_)
    with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
        a.name = "y"  # type: ignore[misc]


# ── register_action: 注册 / 拒绝 ───────────────────────


def test_register_action_increments_registry():
    """register 一个 action → list_actions 返回名"""
    from engine.action_flow import ActionDef, register_action, list_actions

    async def trig(state):
        return False

    async def exec_(state):
        return {}

    register_action(ActionDef(name="balance_low", trigger=trig, execute=exec_))
    assert "balance_low" in list_actions()


def test_register_action_rejects_duplicate_name():
    """同名 action 再注册 → ValueError"""
    from engine.action_flow import ActionDef, register_action

    async def trig(state):
        return False

    async def exec_(state):
        return {}

    register_action(ActionDef(name="dup", trigger=trig, execute=exec_))
    with pytest.raises(ValueError, match="已注册"):
        register_action(ActionDef(name="dup", trigger=trig, execute=exec_))


def test_register_action_rejects_wrong_type():
    """非 ActionDef 实例 → TypeError"""
    from engine.action_flow import register_action
    with pytest.raises(TypeError, match="ActionDef 实例"):
        register_action({"name": "fake", "trigger": None, "execute": None})  # type: ignore[arg-type]


# ── action_flow_node 行为 ─────────────────────────────


@pytest.mark.asyncio
async def test_action_flow_empty_registry_returns_empty_update():
    """空 registry → 返 {}（noop，确保 moii 现路径不破）"""
    from engine.action_flow import action_flow_node
    result = await action_flow_node({"messages": [], "intent": "food"})
    assert result == {}


@pytest.mark.asyncio
async def test_action_flow_trigger_true_calls_execute():
    """trigger 命中 → 调 execute，返其 update

    返值用允许字段（intent / confidence / last_intent）。
    [陈洪印 review #146 v2 P2] 不要用 'response' / 'agent_results'（违反 Phase 1 契约）。
    """
    from engine.action_flow import ActionDef, action_flow_node, register_action

    async def trig(state):
        return state.get("intent") == "food"

    async def exec_(state):
        # action_flow 改写 router intent：把 food 重定向到 food_push，让 dispatcher 走对应 agent
        return {"intent": "food_push", "confidence": 0.95}

    register_action(ActionDef(name="food_push", trigger=trig, execute=exec_))
    result = await action_flow_node({"intent": "food"})
    assert result["intent"] == "food_push"
    assert result["confidence"] == 0.95


@pytest.mark.asyncio
async def test_action_flow_trigger_false_skips_execute():
    """trigger=False → 不调 execute，跳过"""
    from engine.action_flow import ActionDef, action_flow_node, register_action

    execute_called = []

    async def trig(state):
        return False

    async def exec_(state):
        execute_called.append(True)
        return {"x": 1}

    register_action(ActionDef(name="never_trigger", trigger=trig, execute=exec_))
    result = await action_flow_node({"intent": "anything"})
    assert result == {}
    assert not execute_called


@pytest.mark.asyncio
async def test_action_flow_multiple_actions_first_match_wins():
    """多个 action 按注册顺序，第一个 trigger 命中的胜出"""
    from engine.action_flow import ActionDef, action_flow_node, register_action

    async def trig_a(state):
        return False

    async def trig_b(state):
        return True

    async def trig_c(state):
        return True

    async def exec_a(state):
        return {"who": "a"}

    async def exec_b(state):
        return {"who": "b"}

    async def exec_c(state):
        return {"who": "c"}

    register_action(ActionDef(name="a", trigger=trig_a, execute=exec_a))
    register_action(ActionDef(name="b", trigger=trig_b, execute=exec_b))
    register_action(ActionDef(name="c", trigger=trig_c, execute=exec_c))
    result = await action_flow_node({})
    assert result["who"] == "b"  # b 第二个注册，第一个 trigger=True


@pytest.mark.asyncio
async def test_action_flow_trigger_exception_swallowed():
    """trigger 抛异常 → 静默吞掉，继续下一个 action（动作流不阻塞主流程）"""
    from engine.action_flow import ActionDef, action_flow_node, register_action

    async def trig_fail(state):
        raise RuntimeError("trigger blew up")

    async def trig_ok(state):
        return True

    async def exec_fail(state):
        return {"who": "fail"}

    async def exec_ok(state):
        return {"who": "ok"}

    register_action(ActionDef(name="fail_first", trigger=trig_fail, execute=exec_fail))
    register_action(ActionDef(name="ok_second", trigger=trig_ok, execute=exec_ok))
    result = await action_flow_node({})
    # fail_first 的 trigger 抛异常被吞，继续 ok_second
    assert result["who"] == "ok"


@pytest.mark.asyncio
async def test_action_flow_execute_exception_returns_empty():
    """execute 抛异常 → 返 {}（动作流挂了不影响主流程）"""
    from engine.action_flow import ActionDef, action_flow_node, register_action

    async def trig(state):
        return True

    async def exec_fail(state):
        raise RuntimeError("execute blew up")

    register_action(ActionDef(name="exec_fail", trigger=trig, execute=exec_fail))
    result = await action_flow_node({})
    assert result == {}


@pytest.mark.asyncio
async def test_action_flow_execute_returns_none_treated_as_empty():
    """execute 返 None → 当 {} 处理（防 None 传到 LangGraph）"""
    from engine.action_flow import ActionDef, action_flow_node, register_action

    async def trig(state):
        return True

    async def exec_none(state):
        return None  # type: ignore[return-value]

    register_action(ActionDef(name="none_exec", trigger=trig, execute=exec_none))
    result = await action_flow_node({})
    assert result == {}


# ── 返回值契约校验（陈洪印 review #146 P2 #2）─────────


@pytest.mark.asyncio
async def test_action_flow_execute_returns_non_dict_dropped():
    """execute 返非 dict（list/str/int 等）→ drop 返 {}，不抛异常穿透节点

    [陈洪印 review #146 P2 #2] 没有这个保护 `sorted(update.keys())` 会抛
    AttributeError，违反"动作流挂了不阻塞主流程"。"""
    from engine.action_flow import ActionDef, action_flow_node, register_action

    async def trig(state):
        return True

    for i, bad_update in enumerate(["string-not-dict", ["list", "items"], 42, (1, 2)]):
        async def exec_bad(state, _v=bad_update):
            return _v

        register_action(ActionDef(name=f"bad_{i}", trigger=trig, execute=exec_bad))
        result = await action_flow_node({})
        assert result == {}, f"非 dict 返值 {bad_update!r} 没被 drop"
        from engine.action_flow import clear_registry
        clear_registry()


# ── graph 路径接入（router → action_flow → dispatcher）─────


def test_build_graph_includes_action_flow_node():
    """build_graph 路径含 action_flow 节点"""
    from engine.graph import build_graph
    g = build_graph()
    assert "action_flow" in g.nodes
    assert "router" in g.nodes
    assert "dispatcher" in g.nodes


def test_action_flow_node_between_router_and_dispatcher():
    """graph compile 不抛 — 路径 router → action_flow → dispatcher 合法"""
    from engine.graph import build_graph
    g = build_graph()
    compiled = g.compile()
    assert compiled is not None


@pytest.mark.asyncio
async def test_graph_executes_router_then_action_flow_then_dispatcher():
    """[陈洪印 review #146 P2 #4] 真正验证边 router → action_flow → dispatcher
    的执行顺序，不只验节点存在 + compile 不抛。"""
    from engine.graph import build_graph
    from langchain_core.messages import HumanMessage

    call_order: list[str] = []

    async def fake_intake(state):
        call_order.append("intake")
        return {}

    async def fake_router(state):
        call_order.append("router")
        return {"intent": "food", "confidence": 0.9}

    async def fake_action_flow(state):
        call_order.append("action_flow")
        # action_flow 看到 router 的输出
        assert state.get("intent") == "food"
        return {}

    async def fake_dispatcher(state):
        call_order.append("dispatcher")
        # dispatcher 看到 router + action_flow 后的 state
        assert state.get("intent") == "food"
        return {"agent_results": [{"intent": "food"}]}

    async def fake_aggregator(state):
        call_order.append("aggregator")
        return {"response": "ok"}

    g = build_graph(
        intake_fn=fake_intake,
        router_fn=fake_router,
        action_flow_fn=fake_action_flow,
        dispatcher_fn=fake_dispatcher,
        aggregator_fn=fake_aggregator,
    )
    compiled = g.compile()
    await compiled.ainvoke({"messages": [HumanMessage(content="点份炒饭")]})

    assert call_order == ["intake", "router", "action_flow", "dispatcher", "aggregator"], \
        f"边顺序错: {call_order}"


def test_build_graph_injects_custom_action_flow_fn():
    """[陈洪印 review #146 P1 #3] build_graph 应接受 action_flow_fn 注入"""
    from engine.graph import build_graph

    async def fake_action_flow(state):
        return {}

    g = build_graph(action_flow_fn=fake_action_flow)
    assert "action_flow" in g.nodes
    compiled = g.compile()
    assert compiled is not None


def test_build_graph_default_action_flow_fn_uses_engine_module():
    """action_flow_fn=None → 用 engine.action_flow.action_flow_node 默认实现"""
    from engine.graph import build_graph
    g = build_graph()  # action_flow_fn 默认 None
    assert "action_flow" in g.nodes
    compiled = g.compile()
    assert compiled is not None


@pytest.mark.asyncio
async def test_build_graph_state_schema_with_action_flow_preserves_bot8p_fields():
    """[陈洪印 review #146 P2 #4] state_schema=Bot8pState + action_flow_fn 注入
    完整链路跑下来 bot8p 专属字段（shop_id/owner_id）不被 drop。"""
    from engine.graph import build_graph
    from core.state import Bot8pState
    from langchain_core.messages import HumanMessage

    seen_in_action_flow: dict[str, object] = {}

    async def fake_intake(state):
        return {"auth_level": "operator"}

    async def fake_router(state):
        return {"intent": "knowledge", "confidence": 0.9}

    async def capturing_action_flow(state):
        seen_in_action_flow["shop_id"] = state.get("shop_id")
        seen_in_action_flow["owner_id"] = state.get("owner_id")
        seen_in_action_flow["intent"] = state.get("intent")
        return {}

    async def fake_dispatcher(state):
        # action_flow 之后 dispatcher 仍能看到 bot8p 字段（不丢）
        assert state.get("shop_id") == "S100"
        assert state.get("owner_id") == "u1"
        return {"agent_results": [{"intent": "knowledge"}]}

    async def fake_aggregator(state):
        return {"response": "ok"}

    g = build_graph(
        intake_fn=fake_intake,
        router_fn=fake_router,
        action_flow_fn=capturing_action_flow,
        dispatcher_fn=fake_dispatcher,
        aggregator_fn=fake_aggregator,
        state_schema=Bot8pState,
    )
    compiled = g.compile()
    initial: Bot8pState = {
        "messages": [HumanMessage(content="今天营收")],
        "shop_id": "S100",
        "owner_id": "u1",
    }
    await compiled.ainvoke(initial)

    assert seen_in_action_flow["shop_id"] == "S100"
    assert seen_in_action_flow["owner_id"] == "u1"
    assert seen_in_action_flow["intent"] == "knowledge"
