"""[MOII-365 / fix #121 P1] 反向训练 — 真正 compiled graph 端到端测试。

陈洪印 review #121 漏的 P1：原 test_reverse_training_e2e.py 手 mock 链路，
没跑 compiled LangGraph。如果 BaseState/MoiiState schema 漏字段，LangGraph
reducer 会 drop `explicit_memory_written` / `reverse_trained`，节点间字段传
不过去 — 现象就是「写 fact 成功但 ack 不返」。

本文件用 build_graph().compile() 跑完整 intake → router → action_flow →
dispatcher → aggregator 链路，验证：
1. AC-2 schema 字段在 graph 中能传递（explicit_memory_written / reverse_trained / awaiting_memory_fact）
2. AC-5 4 类场景矩阵：
   - explicit 触发词 + 纯记忆指令 → reverse_training_ack
   - explicit 触发词 + 复合任务 → dispatch skill agent + reload memory（P2#2）
   - 触发词命中 但 fact 抽不到 → awaiting_memory_fact → clarify（P2#1）
   - inferred 隐式偏好 → dispatch skill agent（不 short-circuit）
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import HumanMessage

from core.state import MoiiState
from engine.graph import build_graph


@pytest.fixture(autouse=True)
def _set_skills_dir():
    """[必须] dispatcher 调用 list_skills() 前需 set_skills_dir()。"""
    from pathlib import Path
    from engine.skill_loader import set_skills_dir
    skills_root = Path(__file__).resolve().parents[1] / "apps" / "moii" / "skills"
    set_skills_dir(skills_root)
    yield


# ── 公共 mock：把 router 拦截 + skill agent 拦截 + memory_writer 拦截 ──


@pytest.fixture
def patch_router_to_intent():
    """让 router 返指定 intent + confidence，不调真 LLM"""
    def _patch(intent: str = "food", confidence: float = 0.9):
        async def fake_impl(state):
            return {"intent": intent, "confidence": confidence}
        return patch("engine.nodes.router._router_impl", new=fake_impl)
    return _patch


@pytest.fixture
def patch_save_facts_ok():
    """模拟 save_facts 成功（返写入数）"""
    async def _ok(paper_id, facts, conversation_id, site_id=""):
        return len(facts)
    return patch("engine.nodes.intake.save_facts", new=_ok)


@pytest.fixture
def patch_user_init():
    """绕过 user.init 上游调用（要 paper_id 但不要真 8 圈 API）"""
    async def _fake_init(args, client=None):
        return {"success": True, "data": {"summary": "", "session_id": 1}}
    async def _fake_memget(args, client=None):
        return {"success": True, "data": {"profile": "", "facts": []}}
    async def _fake_record(args, client=None):
        return {"success": True, "data": {}}

    def _build():
        async def execute_tool_stub(name, args, **kw):
            if name == "user.init":
                return await _fake_init(args)
            if name == "memory.get":
                return await _fake_memget(args)
            if name == "memory.record":
                return await _fake_record(args)
            return {"success": True, "data": {}}
        return patch("engine.nodes.intake.execute_tool", new=execute_tool_stub)
    return _build


# ── 场景 1: explicit 触发词 + 纯记忆指令 → reverse_training_ack ──


@pytest.mark.asyncio
async def test_explicit_pure_memory_short_circuits_to_ack(
    patch_router_to_intent, patch_save_facts_ok, patch_user_init,
):
    """[AC-2 + AC-5 #1] 「记住我喜欢辣」纯记忆指令 → dispatcher 短路返 reverse_training_ack。

    验 schema 字段 explicit_memory_written 真的从 intake 传到 dispatcher
    （旧 bug：BaseState 漏字段 → reducer drop → dispatcher 永远 not None）。
    """
    graph = build_graph()
    compiled = graph.compile()

    initial: MoiiState = {
        "messages": [HumanMessage(content="记住我喜欢辣")],
        "paper_id": "u1",
        "site_id": "s1",
        "session_id": 1,
        "auth_level": "identified",
        "user_memory": "",
    }

    with patch_router_to_intent("food"), patch_save_facts_ok, patch_user_init():
        result = await compiled.ainvoke(initial)

    # 关键断言：schema 字段在 final state 中可见（说明 reducer 没 drop）
    assert result.get("explicit_memory_written"), \
        "explicit_memory_written 没到 final state — schema 字段被 LangGraph drop！"
    assert result.get("reverse_trained") is True
    # dispatcher 短路出 ack（不调 skill agent）
    agent_results = result.get("agent_results") or []
    assert agent_results, "agent_results 为空"
    assert agent_results[0]["intent"] == "reverse_training_ack"
    assert "已记下" in agent_results[0]["result"]["answer"] or \
        "记住" in agent_results[0]["result"]["answer"]


# ── 场景 2: explicit 触发词 + 复合任务 → 不短路 + reload memory ──


@pytest.mark.asyncio
async def test_explicit_compound_does_not_short_circuit_and_reloads_memory(
    patch_router_to_intent, patch_save_facts_ok, patch_user_init,
):
    """[AC-5 #2 + P2#2] 「记住我喜欢辣，再推荐点零食」复合 → 不短路 + reload user_memory"""
    graph = build_graph()
    compiled = graph.compile()

    initial: MoiiState = {
        "messages": [HumanMessage(content="记住我喜欢辣，再推荐点零食")],
        "paper_id": "u1",
        "site_id": "s1",
        "session_id": 1,
        "auth_level": "identified",
        "user_memory": "",
    }

    # mock memory.get reload 返新 profile
    async def fake_memget_with_pref(name, args, **kw):
        if name == "memory.get":
            return {"success": True, "data": {"profile": "口味偏好: 辣", "facts": []}}
        if name == "user.init":
            return {"success": True, "data": {"summary": "", "session_id": 1}}
        return {"success": True, "data": {}}

    # mock run_skill_agent — 不跑真 food agent，记录传入的 context.user_memory
    captured_context: dict = {}

    async def fake_skill_agent(intent, query, context, history=None):
        captured_context.update(context)
        return {"answer": "已推荐辣味零食", "tool_calls": [], "success": True}

    async def fake_inject_prefs(ctx, paper_id):
        # 不调上游，原样返
        return ctx

    with patch_router_to_intent("food"), patch_save_facts_ok, \
         patch("engine.nodes.intake.execute_tool", new=fake_memget_with_pref), \
         patch("engine.tool_registry.execute_tool", new=fake_memget_with_pref), \
         patch("engine.nodes.dispatcher.run_skill_agent", new=fake_skill_agent), \
         patch("engine.nodes.dispatcher._inject_food_prefs", new=fake_inject_prefs):
        result = await compiled.ainvoke(initial)

    # P2#2: user_memory 应该被 reload，skill agent 拿到的 context 含「辣」
    assert "辣" in captured_context.get("user_memory", ""), \
        f"复合任务同轮 reload user_memory 失效: ctx={captured_context.get('user_memory')!r}"

    # 复合任务：explicit_memory_written 在 state，但不短路（intent ≠ reverse_training_ack）
    assert result.get("explicit_memory_written")
    agent_results = result.get("agent_results") or []
    assert agent_results
    assert agent_results[0]["intent"] != "reverse_training_ack", \
        "复合任务被错误短路了"


# ── 场景 3: 触发词命中但 fact 抽不到 → awaiting_memory_fact → clarify ──


@pytest.mark.asyncio
async def test_trigger_hit_but_no_fact_extracted_awaits_clarify(
    patch_router_to_intent, patch_save_facts_ok, patch_user_init,
):
    """[AC-3 / P2#1] 「记住我家有只猫」触发"记住"但 regex 抽不出 fact → clarify 反问"""
    graph = build_graph()
    compiled = graph.compile()

    initial: MoiiState = {
        "messages": [HumanMessage(content="记住我家有只猫")],
        "paper_id": "u1",
        "site_id": "s1",
        "session_id": 1,
        "auth_level": "identified",
        "user_memory": "",
    }

    # mock parse_reverse_training: triggered=True but facts=[]（regex 不认这种自然句）
    from engine.reverse_training import parse_reverse_training as real_parse
    def fake_parse(text):
        return (True, [])  # 强制 trigger=True + 空 facts
    # mock LLM 隐式判定也返空（避免 fall through 命中）
    async def fake_classify(text):
        return (False, [])

    with patch_router_to_intent("clarify", 0.3), patch_save_facts_ok, patch_user_init(), \
         patch("engine.reverse_training.parse_reverse_training", new=fake_parse), \
         patch("engine.reverse_training_llm.classify_implicit_preference", new=fake_classify):
        result = await compiled.ainvoke(initial)

    # 关键断言：awaiting_memory_fact 在 schema 中可传递
    assert result.get("awaiting_memory_fact") is True, \
        "awaiting_memory_fact schema 字段没传 — 检查 BaseState 是否声明该字段"
    # dispatcher 出 clarify
    agent_results = result.get("agent_results") or []
    assert agent_results
    assert agent_results[0]["intent"] == "clarify"
    assert "再说清楚" in agent_results[0]["result"]["answer"] or \
        "具体" in agent_results[0]["result"]["answer"]


# ── 场景 4: inferred 隐式偏好 → 走 skill agent（不短路）──


@pytest.mark.asyncio
async def test_inferred_implicit_pref_dispatches_to_skill(
    patch_router_to_intent, patch_save_facts_ok, patch_user_init,
):
    """[AC-5 #4] 「我不吃香菜」LLM 隐式判定为偏好 → 写 fact，但**不**短路（inferred 走 skill）"""
    graph = build_graph()
    compiled = graph.compile()

    # mock parse_reverse_training 不触发（regex miss），LLM 判定为偏好
    async def fake_classify_pref(text):
        from engine.reverse_training import ExtractedFact
        return (True, [ExtractedFact(category="food", key="dislike", value="香菜",
                                     value_type="string", source="inferred")])

    initial: MoiiState = {
        "messages": [HumanMessage(content="我不吃香菜")],
        "paper_id": "u1",
        "site_id": "s1",
        "session_id": 1,
        "auth_level": "identified",
        "user_memory": "",
    }

    async def fake_skill_agent(intent, query, context, history=None):
        return {"answer": "好的，我记下啦", "tool_calls": [], "success": True}
    async def fake_inject(ctx, paper_id):
        return ctx

    with patch_router_to_intent("food"), patch_save_facts_ok, patch_user_init(), \
         patch("engine.reverse_training.parse_reverse_training", return_value=(False, [])), \
         patch("engine.reverse_training_llm.classify_implicit_preference", new=fake_classify_pref), \
         patch("engine.nodes.dispatcher.run_skill_agent", new=fake_skill_agent), \
         patch("engine.nodes.dispatcher._inject_food_prefs", new=fake_inject):
        result = await compiled.ainvoke(initial)

    # [codex review P2 修复] inferred fact 写了 DB，但 source != explicit → 不进
    # explicit_memory_written，避免 dispatcher 短路成"已记下"假确认
    assert result.get("reverse_trained") is True, "inferred 路径仍应标 reverse_trained"
    assert not result.get("explicit_memory_written"), \
        "inferred fact 不该进 explicit_memory_written（防错误短路）"
    # dispatcher 走正常 skill 路径
    agent_results = result.get("agent_results") or []
    assert agent_results
    assert agent_results[0]["intent"] != "reverse_training_ack", \
        "inferred 不该触发 reverse_training_ack 短路"


# ── schema 字段存在性 sanity（防 BaseState 回退） ──


def test_schema_has_reverse_training_fields():
    """[AC-1] 直接 introspect BaseState 验证 schema 字段已声明"""
    import core.state as st
    annos = st.BaseState.__annotations__
    assert "explicit_memory_written" in annos, "BaseState 漏 explicit_memory_written"
    assert "reverse_trained" in annos, "BaseState 漏 reverse_trained"
    assert "awaiting_memory_fact" in annos, "BaseState 漏 awaiting_memory_fact"


def test_moii_state_inherits_reverse_training_fields():
    """MoiiState 继承 BaseState 应有同样字段"""
    import core.state as st
    # MoiiState 继承自 BaseState — TypedDict 继承会合并 __annotations__
    # 但实际 langgraph 看 BaseState 的字段是否声明
    annos = {**st.BaseState.__annotations__, **st.MoiiState.__annotations__}
    assert "explicit_memory_written" in annos
    assert "reverse_trained" in annos
    assert "awaiting_memory_fact" in annos
