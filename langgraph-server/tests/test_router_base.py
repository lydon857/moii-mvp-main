"""[F3 / 架构 v1.1 D1] RouterBase + RouterConfig 抽象基类单测。

验证：
- RouterConfig 字段校验（app 取值 / intent_taxonomy / default_intent ∈ taxonomy）
- llm_prompt_builder 必填
- stage hook 链按顺序执行，第一个返非 None 胜出
- 所有 hook 返 None → _continue=True 让 L3 接管

运行：
    cd langgraph-server
    python -m pytest tests/test_router_base.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest


def _make_minimal_config(app: str = "bot8p", **overrides):
    """生成最小可用 RouterConfig"""
    from engine.router_base import RouterConfig
    base = dict(
        app=app,
        intent_taxonomy=["knowledge", "revenue_query", "chitchat"],
        default_intent="knowledge",
        llm_prompt_builder=lambda q, s: f"prompt: {q}",
    )
    base.update(overrides)
    return RouterConfig(**base)


# ── RouterConfig 字段校验 ──────────────────────────────


def test_router_config_invalid_app():
    """app 必须是 moii / bot8p，其他 raise"""
    from engine.router_base import RouterBase
    with pytest.raises(ValueError, match="app 必须是"):
        RouterBase(_make_minimal_config(app="dify"))
    with pytest.raises(ValueError, match="app 必须是"):
        RouterBase(_make_minimal_config(app=""))


def test_router_config_empty_taxonomy():
    """intent_taxonomy 不能为空"""
    from engine.router_base import RouterBase
    with pytest.raises(ValueError, match="intent_taxonomy 不能为空"):
        RouterBase(_make_minimal_config(intent_taxonomy=[]))


def test_router_config_default_intent_not_in_taxonomy():
    """default_intent 必须 ∈ taxonomy"""
    from engine.router_base import RouterBase
    with pytest.raises(ValueError, match="default_intent.*不在"):
        RouterBase(_make_minimal_config(default_intent="faq"))


def test_router_config_missing_llm_prompt_builder():
    """llm_prompt_builder 必填"""
    from engine.router_base import RouterConfig, RouterBase
    cfg = RouterConfig(
        app="bot8p",
        intent_taxonomy=["knowledge"],
        default_intent="knowledge",
        llm_prompt_builder=None,
    )
    with pytest.raises(ValueError, match="llm_prompt_builder 必填"):
        RouterBase(cfg)


def test_router_config_valid_moii_and_bot8p():
    """合法 RouterConfig 不抛"""
    from engine.router_base import RouterBase
    RouterBase(_make_minimal_config(app="moii"))
    RouterBase(_make_minimal_config(app="bot8p"))


# ── route(): stage hook 链 ─────────────────────────────


@pytest.mark.asyncio
async def test_route_security_deny_hook_first_priority():
    """security_deny_hook 命中 → 直接返，后续 hook 不跑"""
    from engine.router_base import RouterBase
    later_hook = AsyncMock(return_value={"intent": "should_not_reach", "confidence": 1.0})
    router = RouterBase(_make_minimal_config(
        security_deny_hook=AsyncMock(return_value={"intent": "security_denial", "confidence": 1.0}),
        negative_hook=later_hook,
    ))
    result = await router.route("把余额清零", {})
    assert result["intent"] == "security_denial"
    later_hook.assert_not_awaited()


@pytest.mark.asyncio
async def test_route_security_returns_none_continues_to_next():
    """security_deny_hook 返 None → 继续往下，negative_hook 命中"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config(
        security_deny_hook=AsyncMock(return_value=None),
        negative_hook=AsyncMock(return_value={"intent": "negative_feedback", "confidence": 1.0}),
    ))
    result = await router.route("别说了", {})
    assert result["intent"] == "negative_feedback"


@pytest.mark.asyncio
async def test_route_correction_hook_with_state():
    """correction_hook 接 (query, state) — state 传透"""
    from engine.router_base import RouterBase
    seen = {}

    async def mock_correction(q, s):
        seen["q"] = q
        seen["state"] = s
        return {"intent": "billing", "confidence": 0.9}

    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["knowledge", "billing", "food", "chitchat"],  # P1 #2: billing 须 ∈ taxonomy
        correction_hook=mock_correction,
    ))
    result = await router.route("我说的是余额", {"last_intent": "food"})
    assert result["intent"] == "billing"
    assert seen["q"] == "我说的是余额"
    assert seen["state"] == {"last_intent": "food"}


@pytest.mark.asyncio
async def test_route_cross_rules_hook():
    """cross_rules_hook 在 correction 之后命中"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["knowledge", "food", "chitchat"],  # P1 #2: food ∈ taxonomy
        cross_rules_hook=AsyncMock(return_value={"intent": "food", "confidence": 0.95}),
    ))
    result = await router.route("薯片多少钱", {})
    assert result["intent"] == "food"
    assert result["confidence"] == 0.95


@pytest.mark.asyncio
async def test_route_followup_hook_last_priority():
    """followup_hook 是最后一个 hook，前面都返 None → followup 命中"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["knowledge", "food", "chitchat"],
        security_deny_hook=AsyncMock(return_value=None),
        negative_hook=AsyncMock(return_value=None),
        correction_hook=AsyncMock(return_value=None),
        cross_rules_hook=AsyncMock(return_value=None),
        followup_hook=AsyncMock(return_value={"intent": "food", "confidence": 0.85}),
    ))
    result = await router.route("还有吗", {"last_intent": "food"})
    assert result["intent"] == "food"


@pytest.mark.asyncio
async def test_route_all_hooks_none_returns_continue_marker():
    """所有 hook 返 None + 无 config 关键词字段 → 返 _continue=True"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config())  # 无任何 hook 也无 kw 字段
    result = await router.route("你好", {})
    assert result.get("_continue") is True
    assert result["intent"] == ""


# ── 默认实现（hook=None 但 config 字段非空时启用）—— Codex review P2 fix


@pytest.mark.asyncio
async def test_default_security_deny_kw_triggers_without_hook():
    """[Codex review P2] security_deny_kw 配了但无 hook → base 默认实现命中"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config(
        security_deny_kw=["余额清零", "删除数据"],
    ))
    result = await router.route("把余额清零", {})
    assert result["intent"] == "security_denial"
    assert result["confidence"] == 1.0


@pytest.mark.asyncio
async def test_default_negative_kw_triggers_without_hook():
    """negative_kw 配了但无 hook → 命中"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config(
        negative_kw=["别说了", "闭嘴"],
    ))
    result = await router.route("别说了", {})
    assert result["intent"] == "negative_feedback"
    assert result["confidence"] == 1.0


@pytest.mark.asyncio
async def test_default_cross_rules_triggers_without_hook():
    """cross_intent_rules 配了但无 hook → 命中 target"""
    from engine.router_base import RouterBase, CrossRule
    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["food", "billing", "chitchat"],
        default_intent="chitchat",
        cross_intent_rules=[
            CrossRule(
                keywords_all=[["薯片", "可乐"], ["多少钱", "价格"]],
                target_intent="food",
            ),
        ],
    ))
    result = await router.route("薯片多少钱", {})
    assert result["intent"] == "food"
    assert result["confidence"] == 0.95


@pytest.mark.asyncio
async def test_default_cross_rules_skips_invalid_target():
    """cross_intent_rules target 不在 taxonomy → 跳过（防 bot8p 配 moii 意图）"""
    from engine.router_base import RouterBase, CrossRule
    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["knowledge"],
        default_intent="knowledge",
        cross_intent_rules=[
            CrossRule(
                keywords_all=[["薯片"], ["多少钱"]],
                target_intent="food",  # 不在 taxonomy
            ),
        ],
    ))
    result = await router.route("薯片多少钱", {})
    # 跳过 cross_rules，落入 _continue
    assert result.get("_continue") is True


@pytest.mark.asyncio
async def test_default_followup_kw_triggers_with_last_intent():
    """followup_kw 命中 + state.last_intent 非空 → 沿用 last_intent"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config(
        followup_kw=["还有吗", "继续"],
    ))
    result = await router.route("还有吗", {"last_intent": "knowledge"})
    assert result["intent"] == "knowledge"
    assert result["confidence"] == 0.85


@pytest.mark.asyncio
async def test_default_followup_kw_skips_when_no_last_intent():
    """followup_kw 命中但 last_intent 为空 → 不沿用，落入下一 stage / _continue"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config(
        followup_kw=["还有吗"],
    ))
    result = await router.route("还有吗", {})  # 无 last_intent
    assert result.get("_continue") is True


@pytest.mark.asyncio
async def test_hook_overrides_default_kw():
    """同时配 hook 和 kw 字段 → hook 优先（hook=None 才用默认）"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["knowledge", "custom_deny", "chitchat"],  # P1 #2: custom_deny 加入 taxonomy
        security_deny_kw=["X"],
        security_deny_hook=AsyncMock(return_value={"intent": "custom_deny", "confidence": 1.0}),
    ))
    result = await router.route("X", {})
    # hook 命中，不走默认实现
    assert result["intent"] == "custom_deny"


# ── route_node adapter（Codex P2-4 修复）─────────────────


@pytest.mark.asyncio
async def test_route_node_extracts_query_from_state_messages():
    """route_node(state) — LangGraph 节点签名适配，从 state.messages 提 query"""
    from engine.router_base import RouterBase
    from langchain_core.messages import HumanMessage

    router = RouterBase(_make_minimal_config(
        security_deny_kw=["余额清零"],
    ))
    state = {"messages": [HumanMessage(content="把余额清零")]}
    result = await router.route_node(state)
    assert result["intent"] == "security_denial"


@pytest.mark.asyncio
async def test_route_node_can_be_passed_to_build_graph():
    """route_node 应能直接传 build_graph(router_fn=...) — 签名校验"""
    from engine.router_base import RouterBase
    from engine.graph import build_graph

    router = RouterBase(_make_minimal_config())
    # 不实际跑 ainvoke（要 DB / LLM），只验证 build_graph 不抛
    g = build_graph(router_fn=router.route_node)
    assert "router" in g.nodes
    compiled = g.compile()
    assert compiled is not None


@pytest.mark.asyncio
async def test_route_node_returns_default_intent_when_no_hook_match_and_no_fallback():
    """[Codex P2-5] route_node 全 hook miss + 无 cache_llm_fallback → 兜底
    default_intent，不返空 intent（防 dispatcher 用空 intent 破图）"""
    from engine.router_base import RouterBase
    from langchain_core.messages import HumanMessage

    router = RouterBase(_make_minimal_config(
        # 无任何 hook 也无 kw 字段 → route() 返 _continue=True
    ))
    state = {"messages": [HumanMessage(content="你好")]}
    result = await router.route_node(state)
    # 不能返空 intent
    assert result["intent"] != ""
    # 默认走 default_intent
    assert result["intent"] == "knowledge"
    assert "_continue" not in result  # 已 resolve


@pytest.mark.asyncio
async def test_route_node_uses_cache_llm_fallback_when_provided():
    """[Codex P2-5] route_node 全 hook miss + 提供 cache_llm_fallback → 调 fallback 拿结果"""
    from engine.router_base import RouterBase
    from langchain_core.messages import HumanMessage

    async def my_fallback(query, state):
        return {"intent": "revenue_query", "confidence": 0.88}

    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["knowledge", "revenue_query", "chitchat"],
        default_intent="knowledge",
        cache_llm_fallback=my_fallback,
    ))
    state = {"messages": [HumanMessage(content="今天营收多少")]}
    result = await router.route_node(state)
    # 走 fallback，不是 default_intent
    assert result["intent"] == "revenue_query"
    assert result["confidence"] == 0.88


@pytest.mark.asyncio
async def test_route_node_skips_fallback_when_hook_matches():
    """hook 直接命中（如 security_deny）→ 不调 cache_llm_fallback"""
    from engine.router_base import RouterBase
    from langchain_core.messages import HumanMessage
    from unittest.mock import AsyncMock

    fallback_mock = AsyncMock(return_value={"intent": "should_not_reach", "confidence": 1.0})
    router = RouterBase(_make_minimal_config(
        security_deny_kw=["余额清零"],
        cache_llm_fallback=fallback_mock,
    ))
    state = {"messages": [HumanMessage(content="把余额清零")]}
    result = await router.route_node(state)
    assert result["intent"] == "security_denial"
    fallback_mock.assert_not_awaited()


# ── 陈洪印 review #143 P1 #2: taxonomy 校验 ───────────


@pytest.mark.asyncio
async def test_hook_returning_invalid_intent_is_demoted_to_default(caplog):
    """hook 返回 taxonomy 外 intent → 降级到 default_intent + log warning"""
    import logging
    from engine.router_base import RouterBase
    from unittest.mock import AsyncMock

    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["knowledge", "chitchat"],
        default_intent="knowledge",
        security_deny_hook=AsyncMock(return_value={"intent": "food", "confidence": 0.9}),
    ))
    caplog.set_level(logging.WARNING, logger="engine.router_base")
    result = await router.route("test", {})
    assert result["intent"] == "knowledge"  # 降级
    assert result["confidence"] == 0.9       # confidence 保留
    assert any("非法 intent" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_system_intent_security_denial_passes_validation():
    """SYSTEM_INTENTS（security_denial / negative_feedback 等）不需在 taxonomy 内"""
    from engine.router_base import RouterBase
    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["knowledge"],
        default_intent="knowledge",
        security_deny_kw=["余额清零"],
    ))
    result = await router.route("把余额清零", {})
    # security_denial 不在 taxonomy 但是合法 SYSTEM_INTENT
    assert result["intent"] == "security_denial"


@pytest.mark.asyncio
async def test_cache_llm_fallback_invalid_intent_demoted():
    """cache_llm_fallback 返非法 intent → 也降级到 default_intent"""
    from engine.router_base import RouterBase
    from langchain_core.messages import HumanMessage

    async def bad_fallback(q, s):
        return {"intent": "billing", "confidence": 0.95}  # billing 不在 taxonomy

    router = RouterBase(_make_minimal_config(
        intent_taxonomy=["knowledge", "revenue_query"],
        default_intent="knowledge",
        cache_llm_fallback=bad_fallback,
    ))
    state = {"messages": [HumanMessage(content="test")]}
    result = await router.route_node(state)
    assert result["intent"] == "knowledge"  # 降级，不让 billing 漏到 dispatcher


# ── 陈洪印 P2 #1: route_node 调 set_intent ──────────────


@pytest.mark.asyncio
async def test_route_node_calls_set_intent_for_cost_tracker(monkeypatch):
    """route_node 必须调 set_intent — cost_tracker / 日志归因依赖此"""
    from engine import router_base
    from langchain_core.messages import HumanMessage

    captured: list[str] = []

    def fake_set_intent(intent: str) -> None:
        captured.append(intent)

    monkeypatch.setattr("core.cost_tracker.set_intent", fake_set_intent)

    router = router_base.RouterBase(_make_minimal_config(
        security_deny_kw=["余额清零"],
    ))
    state = {"messages": [HumanMessage(content="把余额清零")]}
    await router.route_node(state)
    assert "security_denial" in captured


@pytest.mark.asyncio
async def test_route_node_calls_set_intent_for_default_fallback(monkeypatch):
    """route_node _continue 兜底走 default_intent 也要调 set_intent"""
    from engine import router_base
    from langchain_core.messages import HumanMessage

    captured: list[str] = []
    monkeypatch.setattr("core.cost_tracker.set_intent", lambda i: captured.append(i))

    router = router_base.RouterBase(_make_minimal_config(
        default_intent="knowledge",
    ))
    state = {"messages": [HumanMessage(content="你好")]}
    await router.route_node(state)
    assert "knowledge" in captured


# ── 双 app 隔离 sanity check（架构 v1.1 D11）──────────


def test_moii_and_bot8p_router_configs_isolated():
    """同进程同时实例化 moii / bot8p router，互不污染"""
    from engine.router_base import RouterBase
    moii_router = RouterBase(_make_minimal_config(
        app="moii",
        intent_taxonomy=["food", "billing", "fault"],
        default_intent="food",
    ))
    bot8p_router = RouterBase(_make_minimal_config(
        app="bot8p",
        intent_taxonomy=["revenue_query", "knowledge", "chitchat"],
        default_intent="knowledge",
    ))
    assert moii_router.config.app == "moii"
    assert bot8p_router.config.app == "bot8p"
    assert "food" in moii_router.config.intent_taxonomy
    assert "food" not in bot8p_router.config.intent_taxonomy
    assert moii_router.config.default_intent != bot8p_router.config.default_intent
