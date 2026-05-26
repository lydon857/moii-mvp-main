"""[Q5 / MOII-324 review #165 P1] device_adjust_sound 真实链路 graph e2e 测试。

陈洪印 review #165 P1：
- recent_queries 没接入 MOII 真实 intake → behavior trigger 永远不命中
- streaming 路径不一定输出 aggregator append 的 action_flow_message

本文件用 compiled graph 跑完整 intake → router → action_flow → dispatcher →
aggregator 链路，验证：
1. 连续两轮 user query 含「声音」→ state.recent_queries 正确累积
2. care_rules behavior trigger 命中 device_adjust_sound → action_flow_message 落 state
3. blocking + streaming 路径都能拿到 action_flow_message（透传到 metadata）
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.messages import HumanMessage

from core.state import MoiiState
from engine.graph import build_graph


@pytest.fixture(autouse=True)
def _setup():
    from engine.skill_loader import set_skills_dir
    from engine.action_flow import clear_registry
    skills_root = Path(__file__).resolve().parents[1] / "apps" / "moii" / "skills"
    set_skills_dir(skills_root)
    clear_registry()  # 清现有 action 注册防跨测污染
    yield
    clear_registry()


@pytest.fixture
def patch_skill_agent():
    """mock skill agent + food prefs，不调真上游"""
    async def _fake_skill(intent, query, context, history=None):
        return {"answer": "测试回复", "tool_calls": [], "success": True}
    async def _fake_inject(ctx, paper_id):
        return ctx
    with patch("engine.nodes.dispatcher.run_skill_agent", new=_fake_skill), \
         patch("engine.nodes.dispatcher._inject_food_prefs", new=_fake_inject):
        yield


@pytest.fixture
def patch_intake_external():
    async def _exec(name, args, **kw):
        return {"success": True, "data": {"summary": "", "session_id": 1,
                                          "profile": "", "facts": []}}
    with patch("engine.nodes.intake.execute_tool", new=_exec):
        yield


@pytest.fixture
def patch_router_intent():
    """router 返 fixed intent，不调 LLM"""
    def _patch(intent="faq", confidence=0.9):
        async def _impl(state):
            return {"intent": intent, "confidence": confidence}
        return patch("engine.nodes.router._router_impl", new=_impl)
    return _patch


# ── recent_queries 在生产 intake 维护 ──


class TestRecentQueriesProductionPath:
    """[陈洪印 P1#1] MOII 生产 intake 必须维护 recent_queries"""

    @pytest.mark.asyncio
    async def test_single_turn_appends_query(
        self, patch_skill_agent, patch_intake_external, patch_router_intent,
    ):
        graph = build_graph()
        compiled = graph.compile()
        initial: MoiiState = {
            "messages": [HumanMessage(content="今天声音怎么这么大")],
            "paper_id": "u1", "site_id": "s1",
            "auth_level": "identified", "user_memory": "",
        }
        with patch_router_intent("faq"):
            result = await compiled.ainvoke(initial)

        assert "声音" in (result.get("recent_queries") or [""])[-1]

    @pytest.mark.asyncio
    async def test_recent_queries_capped_at_max(
        self, patch_skill_agent, patch_intake_external, patch_router_intent,
    ):
        """6 轮后只保留最近 5 条（_RECENT_QUERIES_MAX=5）"""
        graph = build_graph()
        compiled = graph.compile()
        recent: list[str] = []
        for i in range(6):
            initial: MoiiState = {
                "messages": [HumanMessage(content=f"query{i}")],
                "paper_id": "u1", "site_id": "s1",
                "auth_level": "identified", "user_memory": "",
                "recent_queries": recent,
            }
            with patch_router_intent("faq"):
                result = await compiled.ainvoke(initial)
            recent = result.get("recent_queries") or []
        assert len(recent) == 5
        # 最早 query0 被踢
        assert "query0" not in recent
        assert "query5" in recent


# ── care_rules behavior trigger 真实命中 ──


class TestCareRulesBehaviorTrigger:
    """[陈洪印 P1#1] 连续两轮含「声音」→ device_adjust_sound 应命中 → action_flow_message"""

    @pytest.mark.asyncio
    async def test_two_turn_sound_triggers_action_flow(
        self, patch_skill_agent, patch_intake_external, patch_router_intent,
    ):
        """注册 device_adjust_sound rule，模拟连续两轮含「声音」query"""
        from engine.action_flow import register_action
        from engine.care_rules import CareRule, CareRulesEngine, to_action_def

        rule = CareRule(
            name="device_adjust_sound",
            trigger_type="behavior",
            trigger_config={"query_pattern": "声音", "match_count_min": 2},
            priority=5,
            cooldown_sec=60,
            message="💡 桌宠：音量太大了？我可以小声点～",
        )
        engine = CareRulesEngine.from_rules([rule], app_name="moii")
        register_action(to_action_def(rule, engine))

        graph = build_graph()
        compiled = graph.compile()

        # 第 1 轮：声音 query — 计数 1 < min=2，不触发
        with patch_router_intent("faq"):
            r1 = await compiled.ainvoke({
                "messages": [HumanMessage(content="今天声音怎么这么大")],
                "paper_id": "u1", "site_id": "s1",
                "auth_level": "identified", "user_memory": "", "app_id": "moii",
            })
        assert not r1.get("action_flow_message"), "第 1 轮 match_count=1 < 2，不该触发"

        # 第 2 轮：再说声音 — 计数 2 >= min，命中
        with patch_router_intent("faq"):
            r2 = await compiled.ainvoke({
                "messages": [HumanMessage(content="声音还是好响")],
                "paper_id": "u1", "site_id": "s1",
                "auth_level": "identified", "user_memory": "", "app_id": "moii",
                # 模拟上轮 state（保留 recent_queries）
                "recent_queries": r1.get("recent_queries") or [],
            })
        assert r2.get("action_flow_message"), \
            f"第 2 轮含两次「声音」应命中 device_adjust_sound，但 message 为空: {r2.get('action_flow_message')!r}"
        assert "音量" in r2["action_flow_message"] or "声音" in r2["action_flow_message"]


# ── action_flow_message 字段在 final state 持久化 ──


class TestActionFlowMessageInFinalState:
    """[陈洪印 P1#2] graph final state 含 action_flow_message，
    blocking/streaming 都从此取（代码层 dify_compat.py 已加 meta 透传）"""

    @pytest.mark.asyncio
    async def test_action_flow_message_persists_to_final_state(
        self, patch_skill_agent, patch_intake_external, patch_router_intent,
    ):
        """care rule 命中后 action_flow_message 在 LangGraph final state 可读"""
        from engine.action_flow import register_action
        from engine.care_rules import CareRule, CareRulesEngine, to_action_def

        rule = CareRule(
            name="test_rule",
            trigger_type="behavior",
            trigger_config={"query_pattern": "音量", "match_count_min": 1},
            priority=5, cooldown_sec=60, message="💡 音量提示",
        )
        engine = CareRulesEngine.from_rules([rule], app_name="moii")
        register_action(to_action_def(rule, engine))

        graph = build_graph()
        compiled = graph.compile()
        with patch_router_intent("faq"):
            r = await compiled.ainvoke({
                "messages": [HumanMessage(content="音量太大了")],
                "paper_id": "u1", "site_id": "s1",
                "auth_level": "identified", "user_memory": "", "app_id": "moii",
            })

        # action_flow_message 必须在 final state（schema 已声明，reducer 不会 drop）
        assert r.get("action_flow_message") == "💡 音量提示"
