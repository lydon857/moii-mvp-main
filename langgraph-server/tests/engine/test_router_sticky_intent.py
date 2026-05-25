"""J6：clarify 多轮时复用上一轮 intent（sticky_intent，5-vip）。"""
import pytest

from engine.router_base import RouterBase, RouterConfig


def _make_router() -> RouterBase:
    return RouterBase(RouterConfig(
        app="bot8p",
        intent_taxonomy=["revenue_query", "order_query"],
        default_intent="revenue_query",
        llm_prompt_builder=lambda q, s: "",
    ))


def test_sticky_returns_last_intent_when_clarify_pending():
    r = _make_router()
    state = {"clarify_pending": True, "last_intent": "revenue_query"}
    result = r._run_sticky_clarify(state)
    assert result is not None
    assert result["intent"] == "revenue_query"
    assert result["confidence"] >= 0.8


def test_no_sticky_when_not_pending():
    r = _make_router()
    state = {"clarify_pending": False, "last_intent": "revenue_query"}
    assert r._run_sticky_clarify(state) is None


def test_no_sticky_when_no_last_intent():
    r = _make_router()
    state = {"clarify_pending": True, "last_intent": ""}
    assert r._run_sticky_clarify(state) is None


def test_no_sticky_when_last_intent_key_absent():
    r = _make_router()
    state = {"clarify_pending": True}  # 完全缺失 last_intent 键
    assert r._run_sticky_clarify(state) is None


@pytest.mark.asyncio
async def test_route_returns_sticky_before_keyword_stages():
    """clarify_pending + 合法 last_intent → route() 直接复用，不落到末尾 fallback。"""
    r = _make_router()
    state = {"clarify_pending": True, "last_intent": "order_query"}
    result = await r.route("随便一句话", state)
    assert result["intent"] == "order_query"
    assert not result.get("_continue")
