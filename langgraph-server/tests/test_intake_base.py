"""[F3 / 架构 v1.1 D1 / D10] IntakeBase + IntakeConfig 抽象基类单测。

验证：
- IntakeConfig.app 必须 ∈ {moii, bot8p}
- auth_level_resolver 可选；失败不阻塞主流程
- facts_loader 可选；返 Mapping → 整体注入 state[f"{app}_facts"]
- L1 不遍历 facts dict（D10）

运行：
    cd langgraph-server
    python -m pytest tests/test_intake_base.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest


# ── IntakeConfig 字段校验 ─────────────────────────────


def test_intake_config_invalid_app():
    from engine.intake_base import IntakeBase, IntakeConfig
    with pytest.raises(ValueError, match="app 必须是"):
        IntakeBase(IntakeConfig(app="dify"))


def test_intake_config_valid_moii_and_bot8p():
    from engine.intake_base import IntakeBase, IntakeConfig
    IntakeBase(IntakeConfig(app="moii"))
    IntakeBase(IntakeConfig(app="bot8p"))


# ── intake(): auth_level_resolver ─────────────────────


@pytest.mark.asyncio
async def test_intake_auth_level_set_when_resolver_provided():
    """resolver 返字符串 → updates['auth_level'] 被设（不返完整 state）"""
    from engine.intake_base import IntakeBase, IntakeConfig
    intake = IntakeBase(IntakeConfig(
        app="bot8p",
        auth_level_resolver=lambda s: "operator",
    ))
    updates = await intake.intake({})
    assert updates["auth_level"] == "operator"


@pytest.mark.asyncio
async def test_intake_returns_partial_updates_not_full_state():
    """[Codex review P2 fix] intake 必须返 partial updates dict 不能返完整 state
    （否则 LangGraph reducer-backed 字段如 tool_results 会被重复 merge）"""
    from engine.intake_base import IntakeBase, IntakeConfig
    intake = IntakeBase(IntakeConfig(
        app="moii",
        auth_level_resolver=lambda s: "user",
    ))
    state = {"messages": [1, 2, 3], "tool_results": ["x"], "foo": "bar"}
    updates = await intake.intake(state)
    # 只有 auth_level，不含原 state 的字段
    assert updates == {"auth_level": "user"}
    assert "tool_results" not in updates  # 关键：不被 reducer 重复 add
    assert "foo" not in updates


@pytest.mark.asyncio
async def test_intake_auth_level_resolver_exception_does_not_block():
    """resolver 抛异常 → 静默吞掉，主流程继续；updates 不含 auth_level"""
    from engine.intake_base import IntakeBase, IntakeConfig

    def fail(state):
        raise RuntimeError("oops")

    intake = IntakeBase(IntakeConfig(
        app="moii",
        auth_level_resolver=fail,
    ))
    updates = await intake.intake({"foo": "bar"})
    assert "auth_level" not in updates


@pytest.mark.asyncio
async def test_intake_no_resolver_skips_auth():
    """resolver=None → updates 不含 auth_level"""
    from engine.intake_base import IntakeBase, IntakeConfig
    intake = IntakeBase(IntakeConfig(app="moii"))
    updates = await intake.intake({"x": 1})
    assert "auth_level" not in updates
    # 返空 dict 不影响 LangGraph merge（partial update）
    assert updates == {}


# ── intake(): facts_loader (D10) ──────────────────────


@pytest.mark.asyncio
async def test_intake_facts_loader_injects_namespaced():
    """facts 注入到 updates[f'{app}_facts'] 而非顶层 keys（D10）"""
    from engine.intake_base import IntakeBase, IntakeConfig

    async def loader(state):
        return {"shop_name": "网吧 A", "store_id": "5009992233"}

    intake = IntakeBase(IntakeConfig(app="bot8p", facts_loader=loader))
    updates = await intake.intake({})
    assert "bot8p_facts" in updates
    assert updates["bot8p_facts"]["shop_name"] == "网吧 A"
    # 顶层 keys 不被注入（防 L1 mutate）
    assert "shop_name" not in updates
    assert "store_id" not in updates


@pytest.mark.asyncio
async def test_intake_facts_loader_moii_uses_moii_facts_key():
    """moii app 的 facts 注入 updates['moii_facts']"""
    from engine.intake_base import IntakeBase, IntakeConfig

    async def loader(state):
        return {"user_name": "小李"}

    intake = IntakeBase(IntakeConfig(app="moii", facts_loader=loader))
    updates = await intake.intake({})
    assert "moii_facts" in updates
    assert "bot8p_facts" not in updates


@pytest.mark.asyncio
async def test_intake_facts_loader_returns_none_safe():
    """loader 返 None → 注入 {} 不抛"""
    from engine.intake_base import IntakeBase, IntakeConfig

    async def loader_none(state):
        return None

    intake = IntakeBase(IntakeConfig(app="bot8p", facts_loader=loader_none))
    updates = await intake.intake({})
    assert updates["bot8p_facts"] == {}


@pytest.mark.asyncio
async def test_intake_facts_loader_exception_does_not_block():
    """loader 抛异常 → 静默吞掉，主流程继续；updates 不含 facts"""
    from engine.intake_base import IntakeBase, IntakeConfig

    async def loader_fail(state):
        raise RuntimeError("DB down")

    intake = IntakeBase(IntakeConfig(app="bot8p", facts_loader=loader_fail))
    updates = await intake.intake({"foo": "bar"})
    assert "bot8p_facts" not in updates


# ── 双 app 隔离 sanity ────────────────────────────────


@pytest.mark.asyncio
async def test_moii_and_bot8p_intake_isolated():
    """同进程实例化 moii / bot8p intake，namespace 隔离"""
    from engine.intake_base import IntakeBase, IntakeConfig

    moii_intake = IntakeBase(IntakeConfig(
        app="moii",
        facts_loader=AsyncMock(return_value={"role": "user"}),
    ))
    bot8p_intake = IntakeBase(IntakeConfig(
        app="bot8p",
        facts_loader=AsyncMock(return_value={"role": "operator"}),
    ))

    moii_updates = await moii_intake.intake({})
    bot8p_updates = await bot8p_intake.intake({})

    assert moii_updates["moii_facts"]["role"] == "user"
    assert bot8p_updates["bot8p_facts"]["role"] == "operator"
    assert "bot8p_facts" not in moii_updates
    assert "moii_facts" not in bot8p_updates


# ── BaseState schema 含 facts keys（Codex P2-3 修复）─────────


def test_basestate_schema_has_namespaced_facts_keys():
    """BaseState TypedDict 必须含 moii_facts / bot8p_facts，否则 LangGraph
    在 reducer merge 时 drop（Codex review P2-3）"""
    from core.state import BaseState
    annotations = BaseState.__annotations__
    assert "moii_facts" in annotations, \
        "BaseState 必须含 moii_facts key，否则 LangGraph 在 reducer merge 时 drop"
    assert "bot8p_facts" in annotations, \
        "BaseState 必须含 bot8p_facts key，否则 LangGraph 在 reducer merge 时 drop"
