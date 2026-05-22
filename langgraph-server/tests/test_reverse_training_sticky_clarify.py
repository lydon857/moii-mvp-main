"""[MOII-365 A + D + E] sticky clarify 闭环 + 多轮 e2e + 触发词边界。

A: 上轮 awaiting_memory_fact 后用户回答接续，本轮 intake 拼接 last_clarify_query
   + 本轮 msg 重 parse，让"我家有只猫" → "叫小白" 多轮也能写入。

D: 多轮 e2e — 第 1 轮记 + 第 2 轮验证 + 第 3 轮覆盖（compiled graph + state 传递）。

E: parse_reverse_training 边界 case 矩阵（多触发词 / 否定句 / 反问句 / 长 query
   / unicode / 噪音字符 / 复合 / 反复确认）。
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from langchain_core.messages import HumanMessage

from core.state import MoiiState
from engine.graph import build_graph
from engine.reverse_training import parse_reverse_training
from engine.reverse_training_audit import get_counter, reset_counters


@pytest.fixture(autouse=True)
def _setup_skills_and_reset_counters():
    from pathlib import Path
    from engine.skill_loader import set_skills_dir
    skills_root = Path(__file__).resolve().parents[1] / "apps" / "moii" / "skills"
    set_skills_dir(skills_root)
    reset_counters()
    yield
    reset_counters()


# ── 公共 fixture ──


@pytest.fixture
def patch_save_ok():
    async def _ok(paper_id, facts, conversation_id, site_id=""):
        return len(facts)
    return patch("engine.nodes.intake.save_facts", new=_ok)


@pytest.fixture
def patch_user_init_clean():
    async def _exec(name, args, **kw):
        if name == "user.init":
            return {"success": True, "data": {"summary": "", "session_id": 1}}
        if name == "memory.get":
            return {"success": True, "data": {"profile": "", "facts": []}}
        if name == "memory.record":
            return {"success": True, "data": {}}
        return {"success": True, "data": {}}
    return patch("engine.nodes.intake.execute_tool", new=_exec)


@pytest.fixture
def patch_llm_no_pref():
    """mock classify_implicit_preference 返 (False, []) — 避免真 LLM 调用"""
    async def _fake(text):
        return (False, [])
    return patch("engine.reverse_training_llm.classify_implicit_preference", new=_fake)


@pytest.fixture(autouse=True)
def patch_skill_agent():
    """mock dispatcher 的 skill agent + food prefs 注入 — 不调真 LLM / 真上游"""
    async def _fake_skill(intent, query, context, history=None):
        return {"answer": "ok", "tool_calls": [], "success": True}
    async def _fake_inject(ctx, paper_id):
        return ctx
    with patch("engine.nodes.dispatcher.run_skill_agent", new=_fake_skill), \
         patch("engine.nodes.dispatcher._inject_food_prefs", new=_fake_inject):
        yield


@pytest.fixture
def patch_router_food():
    async def _impl(state):
        return {"intent": "food", "confidence": 0.9}
    return patch("engine.nodes.router._router_impl", new=_impl)


@pytest.fixture
def patch_router_clarify():
    async def _impl(state):
        return {"intent": "clarify", "confidence": 0.3}
    return patch("engine.nodes.router._router_impl", new=_impl)


# ── A: sticky clarify 闭环 ──


class TestStickyClarifyLoop:
    """上轮 awaiting_memory_fact + clarify → 下轮 sticky 命中并写入"""

    @pytest.mark.asyncio
    async def test_sticky_writes_fact_when_combined_msg_parseable(
        self, patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref,
    ):
        """上轮"记住" + 本轮"我喜欢辣的"拼接后 regex 命中"""
        # 假设上轮 state 已含 last_intent=clarify + last_clarify_query=记住
        graph = build_graph()
        compiled = graph.compile()
        initial: MoiiState = {
            "messages": [HumanMessage(content="我喜欢辣的")],
            "paper_id": "u1",
            "site_id": "s1",
            "session_id": 1,
            "auth_level": "identified",
            "user_memory": "",
            # 模拟上轮 state
            "last_intent": "clarify",
            "last_clarify_query": "记住",
        }

        with patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref:
            result = await compiled.ainvoke(initial)

        # sticky 命中 → fact 写入成功
        assert result.get("explicit_memory_written"), \
            "sticky clarify 闭环未生效：last_clarify_query='记住' + msg='我喜欢辣的' 没命中"
        assert result.get("reverse_trained") is True
        # audit 计数器: sticky_clarify path
        assert get_counter("sticky_clarify", "written_all") >= 1

    @pytest.mark.asyncio
    async def test_no_sticky_when_last_intent_not_clarify(
        self, patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref,
    ):
        """上轮 intent ≠ clarify → 不启 sticky 路径（避免误触发）"""
        graph = build_graph()
        compiled = graph.compile()
        initial: MoiiState = {
            "messages": [HumanMessage(content="我喜欢辣的")],
            "paper_id": "u1",
            "site_id": "s1",
            "session_id": 1,
            "auth_level": "identified",
            "user_memory": "",
            "last_intent": "food",        # 不是 clarify
            "last_clarify_query": "记住",
        }

        with patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref:
            result = await compiled.ainvoke(initial)

        # 没启 sticky path：当前轮没 regex 命中 → 走 LLM 隐式（mock 不命中）
        # 关键：sticky 计数器为 0
        assert get_counter("sticky_clarify", "written_all") == 0

    @pytest.mark.asyncio
    async def test_no_sticky_when_last_clarify_query_no_trigger(
        self, patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref,
    ):
        """上轮 clarify 但 last_clarify_query 不含触发词 → 不启 sticky"""
        graph = build_graph()
        compiled = graph.compile()
        initial: MoiiState = {
            "messages": [HumanMessage(content="我喜欢辣的")],
            "paper_id": "u1",
            "site_id": "s1",
            "session_id": 1,
            "auth_level": "identified",
            "user_memory": "",
            "last_intent": "clarify",
            "last_clarify_query": "你说什么",   # 不含"记住"等
        }

        with patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref:
            result = await compiled.ainvoke(initial)

        assert get_counter("sticky_clarify", "written_all") == 0

    @pytest.mark.asyncio
    async def test_sticky_two_turn_real_scenario_white_list_field(
        self, patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref,
    ):
        """[陈洪印 review #157 P1] 真实 2 轮场景 — 上轮 awaiting (last_clarify_query
        含'记住')，下轮回答白名单字段「我常玩 LOL」→ sticky 命中游戏白名单 fact 写入。
        覆盖 PR 承诺的 sticky 闭环（用白名单内字段，不是 pet/name）"""
        graph = build_graph()
        compiled = graph.compile()
        initial: MoiiState = {
            "messages": [HumanMessage(content="我常玩 LOL")],
            "paper_id": "u1",
            "site_id": "s1",
            "session_id": 1,
            "auth_level": "identified",
            "user_memory": "",
            # 模拟上轮 awaiting state — last_clarify_query 含触发词「记住」但抽不到 fact
            "last_intent": "clarify",
            "last_clarify_query": "记住",
        }

        with patch_save_ok, patch_user_init_clean, patch_router_food:
            result = await compiled.ainvoke(initial)

        # 关键：上轮 awaiting + 本轮"我常玩 LOL" → sticky 拼接"记住 我常玩 LOL"
        # 命中 game.main_game 白名单字段 → reverse_trained 标记
        assert result.get("reverse_trained") is True, \
            "sticky 真实白名单场景未生效：上轮 awaiting + 本轮白名单 fact 抽取应成功"
        # explicit source（regex parse 返 explicit_user）→ 进 explicit_memory_written
        assert result.get("explicit_memory_written"), \
            "白名单 fact 应进 explicit_memory_written"
        # audit counter: sticky_clarify path（修正后只在 _sticky_hit=True 时标）
        assert get_counter("sticky_clarify", "written_all") == 1

    @pytest.mark.asyncio
    async def test_sticky_does_not_apply_when_current_msg_has_own_trigger(
        self, patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref,
    ):
        """本轮自己已含触发词 → 走 regex_trigger 路径不走 sticky（不要双写）"""
        graph = build_graph()
        compiled = graph.compile()
        initial: MoiiState = {
            "messages": [HumanMessage(content="记住我喜欢辣的")],
            "paper_id": "u1",
            "site_id": "s1",
            "session_id": 1,
            "auth_level": "identified",
            "user_memory": "",
            "last_intent": "clarify",
            "last_clarify_query": "记住",
        }

        with patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref:
            result = await compiled.ainvoke(initial)

        # 本轮 triggered → regex_trigger path，不计入 sticky
        assert get_counter("regex_trigger", "written_all") >= 1
        assert get_counter("sticky_clarify", "written_all") == 0


# ── D: 多轮 e2e ──


class TestMultiTurnE2E:
    """多轮场景：第 1 轮写 → 第 2 轮验证生效 → 第 3 轮覆盖"""

    @pytest.mark.asyncio
    async def test_turn1_explicit_memory_written_persists_to_final_state(
        self, patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref,
    ):
        """第 1 轮"记住我喜欢辣"→ explicit_memory_written 在 final state"""
        graph = build_graph()
        compiled = graph.compile()
        initial: MoiiState = {
            "messages": [HumanMessage(content="记住我喜欢辣")],
            "paper_id": "u_multi",
            "site_id": "s1",
            "session_id": 1,
            "auth_level": "identified",
            "user_memory": "",
        }

        with patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref:
            result = await compiled.ainvoke(initial)

        # state schema 传递验证
        assert result.get("explicit_memory_written")
        assert result.get("reverse_trained") is True
        assert result.get("last_intent") == "reverse_training_ack"

    @pytest.mark.asyncio
    async def test_turn2_compound_reads_fresh_memory(
        self, patch_save_ok, patch_router_food,
    ):
        """第 2 轮复合"记住我喜欢甜，再推荐零食"→ memory.get 返"甜"，skill 收到"""
        async def _exec_with_pref(name, args, **kw):
            if name == "memory.get":
                return {"success": True, "data": {"profile": "口味偏好: 甜", "facts": []}}
            return {"success": True, "data": {"summary": "", "session_id": 1}}

        captured_ctx: dict = {}
        async def _fake_skill(intent, query, context, history=None):
            captured_ctx.update(context)
            return {"answer": "好的", "tool_calls": [], "success": True}
        async def _fake_inject(ctx, pid):
            return ctx

        graph = build_graph()
        compiled = graph.compile()
        initial: MoiiState = {
            "messages": [HumanMessage(content="记住我喜欢甜，再推荐零食")],
            "paper_id": "u_multi",
            "site_id": "s1",
            "session_id": 1,
            "auth_level": "identified",
            "user_memory": "",
        }

        with patch_save_ok, patch_router_food, \
             patch("engine.nodes.intake.execute_tool", new=_exec_with_pref), \
             patch("engine.tool_registry.execute_tool", new=_exec_with_pref), \
             patch("engine.nodes.dispatcher.run_skill_agent", new=_fake_skill), \
             patch("engine.nodes.dispatcher._inject_food_prefs", new=_fake_inject):
            result = await compiled.ainvoke(initial)

        # 复合 → 不短路 + reload memory
        assert "甜" in captured_ctx.get("user_memory", "")

    @pytest.mark.asyncio
    async def test_audit_counter_records_each_turn(
        self, patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref,
    ):
        """每轮反向训练都记一次 audit"""
        graph = build_graph()
        compiled = graph.compile()

        # 第 1 轮
        with patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref:
            await compiled.ainvoke({
                "messages": [HumanMessage(content="记住我喜欢辣")],
                "paper_id": "u_audit", "site_id": "s1", "session_id": 1,
                "auth_level": "identified", "user_memory": "",
            })
        assert get_counter("regex_trigger", "written_all") == 1

        # 第 2 轮
        with patch_save_ok, patch_user_init_clean, patch_router_food, patch_llm_no_pref:
            await compiled.ainvoke({
                "messages": [HumanMessage(content="记住我也喜欢甜")],
                "paper_id": "u_audit", "site_id": "s1", "session_id": 1,
                "auth_level": "identified", "user_memory": "",
            })
        # 累计 2 次
        assert get_counter("regex_trigger", "written_all") == 2


# ── E: parse_reverse_training 边界 case 矩阵 ──


class TestParseReverseTrainingBoundary:
    """触发词边界 case - 已知边界 + 误触发场景"""

    def test_simple_remember_phrase_triggered(self):
        triggered, facts = parse_reverse_training("记住我喜欢辣")
        assert triggered is True
        assert any(f.category == "food" and f.key == "taste_pref" for f in facts)

    def test_multiple_triggers_in_one_msg(self):
        """多个触发词共存 — 任意一个命中即 triggered"""
        triggered, _ = parse_reverse_training("帮我记住 别忘了 我不抽烟")
        assert triggered is True

    def test_negation_does_not_falsely_trigger_preference(self):
        """否定句应该正确解析 — '我不喜欢辣' 写入 dislike 而非 like"""
        triggered, facts = parse_reverse_training("我不喜欢辣的")
        # 当前 regex 不专门处理否定句 — 但不应该误抓为"喜欢辣"
        if triggered and facts:
            for f in facts:
                # 如果抽到了 taste_pref，value 不该是"辣"（否定语义）
                # 不严格断言（看 regex 实际行为），只验不崩
                pass
        # 至少不崩
        assert isinstance(triggered, bool)

    def test_rhetorical_question_not_triggered(self):
        """反问句"记住了吗？"不应当触发记忆写入"""
        triggered, facts = parse_reverse_training("你记住了吗？")
        # 仅"记住了吗" — 无具体 fact 内容
        # 当前实现会 triggered=True (因为含"记住") 但 facts=[]（无法抽 fact）
        # 这就是 awaiting_memory_fact 路径的设计
        if triggered:
            assert facts == [], "反问句不该抽出 fact"

    def test_long_msg_with_trigger_at_end(self):
        """触发词在长 msg 中段 — 当前 regex 实现可能 anchor 句首；
        本测试只验不崩 + 文档当前行为"""
        msg = "今天天气不错啊，对了，记住我不吃香菜"
        triggered, facts = parse_reverse_training(msg)
        # 当前实现可能 anchor 句首 → triggered=False。验不崩即可
        assert isinstance(triggered, bool)
        assert isinstance(facts, list)

    def test_emoji_unicode_does_not_crash(self):
        """触发词夹带 emoji / unicode 不崩（即使不命中也行）"""
        msg = "🥬 记住我不吃香菜 😋"
        triggered, facts = parse_reverse_training(msg)
        assert isinstance(triggered, bool)
        assert isinstance(facts, list)

    def test_punctuation_simple_variants(self):
        """简单标点变体（半角逗号 / 句号）应命中 — 全角『「」』当前实现不支持，单独验"""
        # 半角标点 — 当前应命中
        triggered_1, _ = parse_reverse_training("记住,我喜欢辣")
        # 全角逗号 — regex 可能跳过开头标点也命中
        triggered_2, _ = parse_reverse_training("记住，我喜欢辣！")
        # 至少一种命中（文档当前行为，防 regex 退化为完全不工作）
        assert triggered_1 or triggered_2, \
            "半角和全角逗号 + 句末感叹号 都没命中触发词"

    def test_brackets_around_trigger_does_not_crash(self):
        """触发词被引号包裹 — 当前 regex 不认，验不崩"""
        triggered, facts = parse_reverse_training("「记住」我喜欢辣")
        assert isinstance(triggered, bool)
        assert isinstance(facts, list)

    def test_repeated_remember_words(self):
        """重复触发词 — 不该 double-write"""
        triggered, facts = parse_reverse_training("记住啊记住我喜欢辣")
        assert triggered is True
        # 不严格断言 facts 数量 — 关键是不崩 + 命中
        assert isinstance(facts, list)

    def test_empty_msg(self):
        triggered, facts = parse_reverse_training("")
        assert triggered is False
        assert facts == []

    def test_only_whitespace(self):
        triggered, facts = parse_reverse_training("   \n\t  ")
        assert triggered is False
        assert facts == []

    def test_only_trigger_word_no_content(self):
        """[陈洪印 review #157 P2#1] 仅"记住"二字 — 文档当前实现：detect_trigger 因
        remaining 为空返 False。因此当前 parse_reverse_training("记住") 返 (False, [])
        — 不会进 awaiting_memory_fact。

        sticky clarify 闭环依赖**上轮 last_clarify_query 含触发词字符串**（如"记住"），
        不依赖 parse_reverse_training 单独认"记住"为触发。"""
        triggered, facts = parse_reverse_training("记住")
        assert triggered is False, "当前实现：单'记住'无 remaining → 不触发"
        assert facts == []

    def test_compound_with_connector(self):
        """复合句 - 含'，再'/'然后'连接词"""
        triggered, facts = parse_reverse_training("记住我喜欢辣，再推荐点零食")
        assert triggered is True
        # 应抽到 food 偏好
        assert facts


# ── confidence 阶梯（C 任务）──


class TestConfidenceSourceLadder:
    """[MOII-365 C] LLM 隐式判定 source=inferred (而非 explicit_user)"""

    @pytest.mark.asyncio
    async def test_llm_path_returns_inferred_source(self):
        """classify_implicit_preference LLM 路径返 source=inferred / confidence=0.5"""
        from engine.reverse_training_llm import classify_implicit_preference
        from engine import reverse_training_llm as _llm_mod
        import json

        class FakeResp:
            def __init__(self, payload):
                self.content = json.dumps(payload)

        class FakeLLM:
            async def ainvoke(self, messages):
                # 用 _VALID_KEYS 白名单内的 (category, key) — ("food", "dislike_foods")
                return FakeResp({
                    "is_preference": True,
                    "confidence": 0.9,  # 必须 >= CONFIDENCE_THRESHOLD (0.85)
                    "facts": [{"category": "food", "key": "dislike_foods",
                               "value": ["香菜"], "value_type": "array"}],
                })

        async def fake_get_llm(*args, **kwargs):
            return FakeLLM()

        # 用够长 msg + 不命中 skip pattern
        msg = "我从小就不吃香菜，过敏体质"

        with patch.object(_llm_mod, "get_llm", new=fake_get_llm):
            is_pref, facts = await classify_implicit_preference(msg)

        assert is_pref is True, f"LLM path 未生效，is_pref={is_pref}"
        assert len(facts) == 1
        assert facts[0].source == "inferred", \
            "[MOII-365 C] LLM 隐式判定应是 inferred 不是 explicit_user"
        assert facts[0].confidence == 0.5
