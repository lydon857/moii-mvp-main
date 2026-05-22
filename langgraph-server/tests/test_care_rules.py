"""[Q2 / MOII-321] care_rules 引擎单测。

覆盖：
- CareRule dataclass: 字段契约 + frozen + __post_init__ 校验
- 4 类 trigger 求值: time_window / state / behavior / accumulator
- CareRulesEngine.match: 优先级降序 + cooldown + 异常吞掉
- CareRulesEngine.mark_triggered: cooldown 写入 + 已注册校验
- _resolve_state_field: dotted path / 缺失 fallback

运行：
    cd langgraph-server
    python -m pytest tests/test_care_rules.py -v
"""

from __future__ import annotations

import time

import pytest

from engine.care_rules import (
    CareRule,
    CareRulesEngine,
    _eval_accumulator,
    _eval_behavior,
    _eval_state,
    _eval_time_window,
    _resolve_state_field,
)


# ── CareRule dataclass ─────────────────────────────────


class TestCareRuleDataclass:
    def test_required_fields_only(self):
        """name / trigger_type / trigger_config 必填，其他有默认值"""
        r = CareRule(name="x", trigger_type="state", trigger_config={"field": "f", "op": "eq", "value": 1})
        assert r.priority == 5
        assert r.cooldown_sec == 3600
        assert r.message == ""
        assert r.intent_override is None

    def test_frozen_dataclass(self):
        """CareRule 不可改字段（lifespan 加载期 immutable）"""
        import dataclasses
        r = CareRule(name="x", trigger_type="state", trigger_config={})
        with pytest.raises((dataclasses.FrozenInstanceError, AttributeError)):
            r.name = "evil"  # type: ignore[misc]

    def test_post_init_rejects_invalid_trigger_type(self):
        with pytest.raises(ValueError, match="trigger_type"):
            CareRule(name="x", trigger_type="weird", trigger_config={})  # type: ignore[arg-type]

    def test_post_init_rejects_priority_out_of_range(self):
        with pytest.raises(ValueError, match="priority"):
            CareRule(name="x", trigger_type="state", trigger_config={}, priority=0)
        with pytest.raises(ValueError, match="priority"):
            CareRule(name="x", trigger_type="state", trigger_config={}, priority=11)

    def test_post_init_rejects_negative_cooldown(self):
        with pytest.raises(ValueError, match="cooldown_sec"):
            CareRule(name="x", trigger_type="state", trigger_config={}, cooldown_sec=-1)


# ── time_window trigger ────────────────────────────────


class TestEvalTimeWindow:
    def _ts_at_hour(self, hour: int) -> float:
        """生成"今天 hour:30:00 本地时间"的 unix ts"""
        lt = time.localtime()
        return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hour, 30, 0, 0, 0, -1))

    def test_within_window_returns_true(self):
        # state["__time_override"] 注入测试时间 12:30
        state = {"__time_override": self._ts_at_hour(12)}
        config = {"start_hour": 11, "end_hour": 13}
        assert _eval_time_window(state, config, time.time()) is True

    def test_before_window_returns_false(self):
        state = {"__time_override": self._ts_at_hour(10)}
        assert _eval_time_window(state, {"start_hour": 11, "end_hour": 13}, time.time()) is False

    def test_after_window_returns_false(self):
        state = {"__time_override": self._ts_at_hour(14)}
        assert _eval_time_window(state, {"start_hour": 11, "end_hour": 13}, time.time()) is False

    def test_cross_midnight_window(self):
        """22:00-02:00 跨午夜窗口，23:00 命中"""
        state = {"__time_override": self._ts_at_hour(23)}
        assert _eval_time_window(state, {"start_hour": 22, "end_hour": 2}, time.time()) is True

    def test_cross_midnight_window_at_1am(self):
        state = {"__time_override": self._ts_at_hour(1)}
        assert _eval_time_window(state, {"start_hour": 22, "end_hour": 2}, time.time()) is True

    def test_missing_config_returns_false(self):
        assert _eval_time_window({}, {}, time.time()) is False
        assert _eval_time_window({}, {"start_hour": 10}, time.time()) is False


# ── state trigger ─────────────────────────────────────


class TestEvalState:
    def test_lt_op(self):
        state = {"user_memory": {"balance": 5}}
        config = {"field": "user_memory.balance", "op": "lt", "value": 10}
        assert _eval_state(state, config, time.time()) is True

    def test_lt_op_false(self):
        state = {"user_memory": {"balance": 15}}
        config = {"field": "user_memory.balance", "op": "lt", "value": 10}
        assert _eval_state(state, config, time.time()) is False

    def test_eq_op(self):
        state = {"intent": "food"}
        config = {"field": "intent", "op": "eq", "value": "food"}
        assert _eval_state(state, config, time.time()) is True

    def test_in_op(self):
        state = {"intent": "food"}
        config = {"field": "intent", "op": "in", "value": ["food", "billing"]}
        assert _eval_state(state, config, time.time()) is True

    def test_field_not_found_returns_false(self):
        config = {"field": "missing.path", "op": "eq", "value": 1}
        assert _eval_state({}, config, time.time()) is False

    def test_unknown_op_returns_false(self):
        state = {"x": 1}
        assert _eval_state(state, {"field": "x", "op": "weird", "value": 1}, time.time()) is False

    def test_type_mismatch_returns_false_no_exception(self):
        """str < int 抛 TypeError，应被吞掉返 False（不阻塞主流程）"""
        state = {"x": "hello"}
        config = {"field": "x", "op": "lt", "value": 10}
        assert _eval_state(state, config, time.time()) is False


# ── behavior trigger ──────────────────────────────────


class TestEvalBehavior:
    def test_pattern_match_count_default_1(self):
        state = {"recent_queries": ["我想玩游戏", "天气怎么样"]}
        config = {"query_pattern": "游戏"}
        assert _eval_behavior(state, config, time.time()) is True

    def test_pattern_min_count_not_met(self):
        state = {"recent_queries": ["我想玩游戏"]}
        config = {"query_pattern": "游戏", "match_count_min": 2}
        assert _eval_behavior(state, config, time.time()) is False

    def test_pattern_min_count_met(self):
        state = {"recent_queries": ["游戏推荐", "什么游戏好玩"]}
        config = {"query_pattern": "游戏", "match_count_min": 2}
        assert _eval_behavior(state, config, time.time()) is True

    def test_empty_pattern_returns_false(self):
        state = {"recent_queries": ["anything"]}
        assert _eval_behavior(state, {"query_pattern": ""}, time.time()) is False

    def test_no_recent_queries_returns_false(self):
        assert _eval_behavior({}, {"query_pattern": "x"}, time.time()) is False
        assert _eval_behavior({"recent_queries": None}, {"query_pattern": "x"}, time.time()) is False

    def test_non_string_items_skipped(self):
        state = {"recent_queries": [None, 123, "游戏", {}]}
        assert _eval_behavior(state, {"query_pattern": "游戏"}, time.time()) is True


# ── accumulator trigger ───────────────────────────────


class TestEvalAccumulator:
    def test_count_above_threshold(self):
        now = 1000.0
        state = {"session_events": [990.0, 995.0, 998.0]}
        config = {"field": "session_events", "threshold": 2, "window_sec": 100}
        assert _eval_accumulator(state, config, now) is True

    def test_count_below_threshold(self):
        now = 1000.0
        state = {"session_events": [990.0]}
        config = {"field": "session_events", "threshold": 2, "window_sec": 100}
        assert _eval_accumulator(state, config, now) is False

    def test_old_items_outside_window_ignored(self):
        now = 1000.0
        state = {"session_events": [100.0, 200.0, 998.0]}  # 前两条超窗
        config = {"field": "session_events", "threshold": 2, "window_sec": 50}
        assert _eval_accumulator(state, config, now) is False

    def test_dict_items_with_ts(self):
        now = 1000.0
        state = {"session_events": [{"ts": 998.0, "type": "login"}, {"ts": 999.0}]}
        config = {"field": "session_events", "threshold": 2, "window_sec": 100}
        assert _eval_accumulator(state, config, now) is True

    def test_non_list_field_returns_false(self):
        state = {"session_events": "not-a-list"}
        config = {"field": "session_events", "threshold": 1, "window_sec": 100}
        assert _eval_accumulator(state, config, 1000.0) is False


# ── _resolve_state_field helper ───────────────────────


class TestResolveStateField:
    def test_top_level_field(self):
        assert _resolve_state_field({"x": 1}, "x") == 1

    def test_nested_dotted_path(self):
        assert _resolve_state_field({"a": {"b": {"c": 42}}}, "a.b.c") == 42

    def test_missing_path_returns_none(self):
        assert _resolve_state_field({"a": {"b": 1}}, "a.c") is None
        assert _resolve_state_field({"a": "scalar"}, "a.b") is None

    def test_none_value_short_circuits(self):
        assert _resolve_state_field({"a": None}, "a.b") is None


# ── CareRulesEngine ───────────────────────────────────


class TestCareRulesEngine:
    def _make_rule(self, **kw) -> CareRule:
        defaults = dict(
            name="r1",
            trigger_type="state",
            trigger_config={"field": "x", "op": "eq", "value": 1},
            priority=5,
            cooldown_sec=60,
            message="m",
        )
        defaults.update(kw)
        return CareRule(**defaults)  # type: ignore[arg-type]

    def test_from_rules_sorts_by_priority_descending(self):
        r_low = self._make_rule(name="low", priority=3)
        r_high = self._make_rule(name="high", priority=8)
        r_mid = self._make_rule(name="mid", priority=5)
        engine = CareRulesEngine.from_rules([r_low, r_high, r_mid])
        assert [r.name for r in engine.rules] == ["high", "mid", "low"]

    def test_match_returns_highest_priority_hit(self):
        # 两个 rule 都触发，priority=8 的胜出
        r1 = self._make_rule(name="lo", priority=3, trigger_config={"field": "x", "op": "eq", "value": 1})
        r2 = self._make_rule(name="hi", priority=8, trigger_config={"field": "x", "op": "eq", "value": 1})
        engine = CareRulesEngine.from_rules([r1, r2])
        hit = engine.match({"x": 1}, now=1000.0)
        assert hit is not None
        assert hit.name == "hi"

    def test_match_returns_none_when_no_rule_hits(self):
        r1 = self._make_rule(name="r1", trigger_config={"field": "x", "op": "eq", "value": 1})
        engine = CareRulesEngine.from_rules([r1])
        assert engine.match({"x": 999}, now=1000.0) is None

    def test_mark_triggered_writes_cooldown(self):
        r1 = self._make_rule(name="r1", cooldown_sec=60)
        engine = CareRulesEngine.from_rules([r1])
        engine.mark_triggered("r1", scope_id="u1", now=1000.0)
        # [陈洪印 review #152 P1#1] cooldown key 现在是 (rule_name, app, scope_id)
        assert engine._cooldown_until[("r1", "moii", "u1")] == 1060.0

    def test_cooldown_blocks_repeat_match(self):
        r1 = self._make_rule(name="r1", cooldown_sec=60, trigger_config={"field": "x", "op": "eq", "value": 1})
        engine = CareRulesEngine.from_rules([r1])
        state = {"x": 1, "paper_id": "u1"}
        # 1000s 触发
        hit = engine.match(state, now=1000.0)
        assert hit is not None
        engine.mark_triggered("r1", scope_id="u1", now=1000.0)
        # 1030s 仍 cooldown 内，不匹配
        assert engine.match(state, now=1030.0) is None
        # 1061s cooldown 过期，再触发
        assert engine.match(state, now=1061.0) is not None

    def test_cooldown_only_affects_that_rule(self):
        """rule A 触发 cooldown 不影响 rule B"""
        r_a = self._make_rule(name="a", priority=5, trigger_config={"field": "x", "op": "eq", "value": 1})
        r_b = self._make_rule(name="b", priority=3, trigger_config={"field": "y", "op": "eq", "value": 2})
        engine = CareRulesEngine.from_rules([r_a, r_b])
        engine.mark_triggered("a", scope_id="u1", now=1000.0)
        # a 在 cooldown，但 b 仍可匹配
        hit = engine.match({"x": 1, "y": 2, "paper_id": "u1"}, now=1030.0)
        assert hit is not None
        assert hit.name == "b"

    # ── [陈洪印 review #152 P1#1] 跨用户 / 跨门店 cooldown 隔离 ──

    def test_cooldown_isolated_across_users_same_app(self):
        """同 rule，user A 触发 cooldown 不影响 user B（同 app）"""
        r = self._make_rule(name="r1", cooldown_sec=60)
        engine = CareRulesEngine.from_rules([r])
        # user A 触发
        state_a = {"x": 1, "paper_id": "userA"}
        hit_a = engine.match(state_a, now=1000.0)
        assert hit_a is not None
        engine.mark_triggered("r1", scope_id="userA", now=1000.0)
        # cooldown 内 user A 被压
        assert engine.match(state_a, now=1030.0) is None
        # 但 user B 仍可触发同 rule
        state_b = {"x": 1, "paper_id": "userB"}
        hit_b = engine.match(state_b, now=1030.0)
        assert hit_b is not None
        assert hit_b.name == "r1"

    def test_cooldown_isolated_across_shops_bot8p(self):
        """同 rule，shop A 触发 cooldown 不影响 shop B（bot8p app）"""
        r = self._make_rule(name="r1", cooldown_sec=60)
        engine = CareRulesEngine.from_rules([r], app_name="bot8p")
        # shop A 触发
        state_a = {"x": 1, "shop_id": "shopA", "app_id": "bot8p"}
        engine.mark_triggered("r1", scope_id="shopA", now=1000.0)
        assert engine.match(state_a, now=1030.0) is None
        # shop B 仍可触发
        state_b = {"x": 1, "shop_id": "shopB", "app_id": "bot8p"}
        assert engine.match(state_b, now=1030.0) is not None

    # ── [陈洪印 review #152 P1#3] 跨 app 隔离 ──

    def test_match_rejects_when_state_app_id_mismatches_engine_app(self):
        """engine 绑定 moii，state.app_id=bot8p → match 直接返 None（防串触发）"""
        r = self._make_rule(name="r1")
        engine = CareRulesEngine.from_rules([r], app_name="moii")
        state = {"x": 1, "app_id": "bot8p"}
        assert engine.match(state, now=1000.0) is None

    def test_match_works_when_state_app_id_matches(self):
        r = self._make_rule(name="r1")
        engine = CareRulesEngine.from_rules([r], app_name="moii")
        state = {"x": 1, "app_id": "moii"}
        assert engine.match(state, now=1000.0) is not None

    def test_match_works_when_state_has_no_app_id(self):
        """state 没设 app_id（向后兼容）→ 不拦截"""
        r = self._make_rule(name="r1")
        engine = CareRulesEngine.from_rules([r], app_name="moii")
        assert engine.match({"x": 1}, now=1000.0) is not None

    def test_from_rules_rejects_invalid_app_name(self):
        r = self._make_rule(name="r1")
        with pytest.raises(ValueError, match="app_name"):
            CareRulesEngine.from_rules([r], app_name="other")

    def test_mark_triggered_unknown_rule_logs_warning(self, caplog):
        engine = CareRulesEngine.from_rules([])
        import logging
        caplog.set_level(logging.WARNING, logger="engine.care_rules")
        engine.mark_triggered("ghost", now=1000.0)
        # 不抛异常，只 warn
        assert "未注册" in caplog.text

    def test_match_swallows_evaluator_exception(self, caplog):
        """rule 求值器异常 → 跳过该 rule 不阻塞"""
        # 构造一个会引发异常的 rule（_resolve 后 op 抛 TypeError 应该被 _eval_state 内部吞掉，
        # 这里我们更狠：直接 monkey-patch _EVALUATORS 让其中一个引发）
        import logging
        from engine import care_rules as cr_mod

        r_bad = self._make_rule(name="bad", priority=8)
        r_ok = self._make_rule(name="ok", priority=3, trigger_config={"field": "x", "op": "eq", "value": 1})
        engine = CareRulesEngine.from_rules([r_bad, r_ok])

        def boom(*_args, **_kw):
            raise RuntimeError("boom")
        original = cr_mod._EVALUATORS["state"]
        cr_mod._EVALUATORS["state"] = boom
        try:
            caplog.set_level(logging.WARNING, logger="engine.care_rules")
            # bad rule 求值抛，应跳过；ok rule 也是 state 但被 monkey-patch 影响 → 也 boom
            # 调整：只 patch bad 不容易，直接验"任何 rule 抛都不影响 match 不挂"
            hit = engine.match({"x": 1}, now=1000.0)
            assert hit is None  # 两个 rule 都被吞，无匹配
            assert "求值异常" in caplog.text
        finally:
            cr_mod._EVALUATORS["state"] = original

    def test_clear_cooldowns(self):
        r1 = self._make_rule(name="r1")
        engine = CareRulesEngine.from_rules([r1])
        engine.mark_triggered("r1", scope_id="u1", now=1000.0)
        assert ("r1", "moii", "u1") in engine._cooldown_until
        engine.clear_cooldowns()
        assert engine._cooldown_until == {}


# ── CareRule → ActionDef 桥接 ──────────────────────────


class TestToActionDef:
    def _make_engine_with_rule(self, **rule_kw):
        from engine.care_rules import to_action_def
        defaults = dict(
            name="r1",
            trigger_type="state",
            trigger_config={"field": "x", "op": "eq", "value": 1},
            priority=5,
            cooldown_sec=60,
            message="hint",
        )
        defaults.update(rule_kw)
        rule = CareRule(**defaults)  # type: ignore[arg-type]
        engine = CareRulesEngine.from_rules([rule])
        return rule, engine, to_action_def(rule, engine)

    def test_returns_action_def_with_rule_name(self):
        from engine.action_flow import ActionDef
        _, _, action = self._make_engine_with_rule()
        assert isinstance(action, ActionDef)
        assert action.name == "r1"

    @pytest.mark.asyncio
    async def test_trigger_returns_true_when_rule_matches(self):
        _, _, action = self._make_engine_with_rule()
        assert await action.trigger({"x": 1}) is True

    @pytest.mark.asyncio
    async def test_trigger_returns_false_when_rule_misses(self):
        _, _, action = self._make_engine_with_rule()
        assert await action.trigger({"x": 999}) is False

    @pytest.mark.asyncio
    async def test_execute_writes_action_flow_message_hint(self):
        _, _, action = self._make_engine_with_rule(message="余额不足提醒")
        update = await action.execute({"x": 1})
        assert update["action_flow_message"] == "余额不足提醒"

    @pytest.mark.asyncio
    async def test_execute_writes_intent_override_when_set(self):
        _, _, action = self._make_engine_with_rule(intent_override="billing")
        update = await action.execute({"x": 1})
        assert update["intent"] == "billing"
        assert update["confidence"] == 0.95

    @pytest.mark.asyncio
    async def test_execute_no_intent_override_omits_intent_key(self):
        _, _, action = self._make_engine_with_rule(intent_override=None)
        update = await action.execute({"x": 1})
        assert "intent" not in update
        assert "confidence" not in update

    @pytest.mark.asyncio
    async def test_execute_marks_cooldown_so_subsequent_trigger_false(self):
        """execute 调用后 cooldown 写入，下次 trigger 短期内返 False"""
        rule, engine, action = self._make_engine_with_rule(cooldown_sec=60)
        # 触发前
        state = {"x": 1, "paper_id": "u1"}
        assert await action.trigger(state) is True
        await action.execute(state)
        # cooldown 已写入 (rule_name, app, scope_id) key
        assert engine._cooldown_until[(rule.name, "moii", "u1")] > 0
        # cooldown 内再 trigger → False
        assert await action.trigger(state) is False

    @pytest.mark.asyncio
    async def test_execute_returns_only_allowed_state_keys(self):
        """[Q1 P2 契约] 不允许返 messages / response / agent_results"""
        _, _, action = self._make_engine_with_rule(
            message="m", intent_override="food",
        )
        update = await action.execute({"x": 1})
        # 不允许的 key 不该出现
        assert "messages" not in update
        assert "response" not in update
        assert "agent_results" not in update
        # 允许的 + 自定义 hint
        assert set(update.keys()) <= {"intent", "confidence", "action_flow_message"}

    @pytest.mark.asyncio
    async def test_execute_uses_scope_id_from_state(self):
        """[陈洪印 review #152 P1#1] execute 写 cooldown 时用 state 抽出的 scope_id"""
        rule, engine, action = self._make_engine_with_rule(cooldown_sec=60)
        await action.execute({"x": 1, "paper_id": "userX"})
        # cooldown 写到 (rule, moii, userX) — 不是全局
        assert (rule.name, "moii", "userX") in engine._cooldown_until
        # 不在全局 / 空 scope
        assert (rule.name, "moii", "") not in engine._cooldown_until

    @pytest.mark.asyncio
    async def test_trigger_returns_false_when_app_mismatch(self):
        """[陈洪印 review #152 P1#3] state.app_id 跟 engine 不匹配 → trigger False"""
        rule, engine, action = self._make_engine_with_rule()
        # engine 默认 moii；state 是 bot8p → engine.match 返 None → trigger False
        assert await action.trigger({"x": 1, "app_id": "bot8p"}) is False

    @pytest.mark.asyncio
    async def test_trigger_for_lower_priority_rule_returns_false_when_higher_hits(self):
        """两条 rule 都 trigger 命中时，只有最高 priority 的那个 to_action_def 返 True"""
        from engine.care_rules import to_action_def
        r_low = CareRule(name="lo", trigger_type="state",
                         trigger_config={"field": "x", "op": "eq", "value": 1},
                         priority=3, cooldown_sec=60, message="lo")
        r_high = CareRule(name="hi", trigger_type="state",
                          trigger_config={"field": "x", "op": "eq", "value": 1},
                          priority=8, cooldown_sec=60, message="hi")
        engine = CareRulesEngine.from_rules([r_low, r_high])
        action_lo = to_action_def(r_low, engine)
        action_hi = to_action_def(r_high, engine)
        # 都触发条件相同，但 engine.match 返 hi → 只 hi 的 trigger 返 True
        assert await action_hi.trigger({"x": 1}) is True
        assert await action_lo.trigger({"x": 1}) is False
