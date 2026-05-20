"""dispatcher_node 单测 — 节点契约级测试，邓晖 5/20 改内部实现不破。

设计原则：
- 测 input state → output dict 的契约，不测内部调用顺序
- mock 外部依赖（LLM / run_skill_agent / _capture_unresolved），让分发逻辑裸露出来
- _try_start_guidance 单独有 test_dispatcher_fault_guidance.py，这里全部 mock 返回 None
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from engine.nodes.dispatcher import (
    _build_decompose_system,
    _decompose_intents,
    _extract_history,
    _maybe_attach_policy,
    _personalized_greeting,
    _run_agents_parallel,
    dispatcher_node,
)


# 覆盖 tests/conftest.py 的同名 autouse fixture——本文件测试不碰 care_simple Redis；
# 但 codex review #10 / #13：空 yield 是隐形地雷，未来 conftest 加共享 fixture 时
# 静默跳过。这里做**真实**的 intent_cache 清理 + SKILLS_DIR 设置（cross-intent
# valid_intents 校验要用），让测试真正隔离。
from pathlib import Path

_MOII_SKILLS_DIR = Path(__file__).parent.parent / "apps" / "moii" / "skills"


@pytest.fixture(autouse=True)
def _reset_care_state():
    from engine import intent_cache as _ic
    from engine import skill_loader as _sl
    from engine.nodes import router as _r
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    _ic._loaded = True
    _prev_seed_loaded = _r._seed_loaded
    _r._seed_loaded = True
    _prev_skills_dir = _sl._SKILLS_DIR
    if _MOII_SKILLS_DIR.exists():
        _sl.set_skills_dir(_MOII_SKILLS_DIR)
    yield
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    _ic._loaded = False
    _r._seed_loaded = _prev_seed_loaded
    _sl._SKILLS_DIR = _prev_skills_dir


# ─────────────────────────────────────────────────
# 纯函数
# ─────────────────────────────────────────────────
#
# 注：原 test_personalized_greeting_appends_hint (parametrized 8 cases) +
# test_personalized_greeting_no_memory_returns_base (1 case) 已删除 —
# #130 把 _personalized_greeting 签名从 (str, user_memory_str) 改成
# (str, facts: dict)，旧 substring 匹配版没了。等价覆盖在 #130 新建的
# tests/test_dispatcher_greeting.py（13 个 case 全覆盖 D3 8 规则 + 边界）。


# _extract_history

def test_extract_history_empty():
    assert _extract_history([]) == []


def test_extract_history_only_user():
    """只有用户消息（最后一条是当前轮）→ 去掉最后一条后为空"""
    msgs = [HumanMessage(content="hi")]
    assert _extract_history(msgs) == []


def test_extract_history_mixed_with_user_last():
    """user/ai 交替，最后是 user（当前轮）→ 去掉它"""
    msgs = [
        HumanMessage(content="q1"),
        AIMessage(content="a1"),
        HumanMessage(content="q2"),
    ]
    out = _extract_history(msgs)
    assert out == [("user", "q1"), ("assistant", "a1")]


def test_extract_history_mixed_with_ai_last_kept():
    """最后是 AI 消息 → 不剥离"""
    msgs = [
        HumanMessage(content="q1"),
        AIMessage(content="a1"),
    ]
    out = _extract_history(msgs)
    assert out == [("user", "q1"), ("assistant", "a1")]


def test_extract_history_respects_n():
    """只保留最近 n 条"""
    msgs = []
    for i in range(10):
        msgs.append(HumanMessage(content=f"q{i}"))
        msgs.append(AIMessage(content=f"a{i}"))
    msgs.append(HumanMessage(content="current"))  # 当前轮，被剥
    out = _extract_history(msgs, n=4)
    assert len(out) == 4
    # 最后 4 条历史应该是 q8 / a8 / q9 / a9
    assert out[-1] == ("assistant", "a9")


# _build_decompose_system

def test_build_decompose_system_contains_available_intents():
    """prompt 里应包含 list_skills() 的内容"""
    with patch("engine.nodes.dispatcher.list_skills", return_value=["billing", "fault", "food"]):
        out = _build_decompose_system()
    assert "billing" in out
    assert "fault" in out
    assert "food" in out
    assert "JSON" in out  # prompt 强调输出格式


# ─────────────────────────────────────────────────
# _decompose_intents — mock LLM
# ─────────────────────────────────────────────────

def _make_fake_llm(content: str):
    """返回一个 AsyncMock：调它的 ainvoke 返回 obj.content == content"""
    fake_resp = type("R", (), {"content": content})()
    llm = AsyncMock()
    llm.ainvoke = AsyncMock(return_value=fake_resp)
    return llm


async def test_decompose_intents_valid_list():
    """LLM 返回合法 JSON 数组 → 校验通过返回"""
    content = json.dumps([
        {"intent": "billing", "sub_query": "查余额"},
        {"intent": "game", "sub_query": "推荐游戏"},
    ])
    with patch("engine.nodes.dispatcher.get_llm", AsyncMock(return_value=_make_fake_llm(content))), \
         patch("engine.nodes.dispatcher.list_skills", return_value=["billing", "game", "faq"]):
        out = await _decompose_intents("查余额再推荐个游戏")
    assert len(out) == 2
    assert out[0]["intent"] == "billing"
    assert out[1]["intent"] == "game"


async def test_decompose_intents_single_dict_wrapped_to_list():
    """LLM 返回单 dict（不是数组）→ 被包成 list"""
    content = json.dumps({"intent": "billing", "sub_query": "查余额"})
    with patch("engine.nodes.dispatcher.get_llm", AsyncMock(return_value=_make_fake_llm(content))), \
         patch("engine.nodes.dispatcher.list_skills", return_value=["billing", "faq"]):
        out = await _decompose_intents("查余额")
    assert len(out) == 1
    assert out[0]["intent"] == "billing"


async def test_decompose_intents_invalid_json_fallback_faq():
    """JSON 解析失败 → fallback 单意图 faq"""
    with patch("engine.nodes.dispatcher.get_llm", AsyncMock(return_value=_make_fake_llm("not json{{"))), \
         patch("engine.nodes.dispatcher.list_skills", return_value=["faq"]):
        out = await _decompose_intents("胡言乱语")
    assert out == [{"intent": "faq", "sub_query": "胡言乱语"}]


async def test_decompose_intents_unknown_intent_filtered_then_fallback():
    """LLM 返回 intent 不在 list_skills() → 被过滤；过滤后全空 → fallback"""
    content = json.dumps([{"intent": "magic_unknown", "sub_query": "foo"}])
    with patch("engine.nodes.dispatcher.get_llm", AsyncMock(return_value=_make_fake_llm(content))), \
         patch("engine.nodes.dispatcher.list_skills", return_value=["faq", "billing"]):
        out = await _decompose_intents("foo")
    # 全部不合法 → fallback
    assert out == [{"intent": "faq", "sub_query": "foo"}]


async def test_decompose_intents_partially_valid_kept():
    """LLM 返回 valid + invalid 混合 → 只保留 valid"""
    content = json.dumps([
        {"intent": "billing", "sub_query": "查余额"},
        {"intent": "magic_unknown", "sub_query": "x"},
        {"intent": "food", "sub_query": "可乐"},
    ])
    with patch("engine.nodes.dispatcher.get_llm", AsyncMock(return_value=_make_fake_llm(content))), \
         patch("engine.nodes.dispatcher.list_skills", return_value=["billing", "food", "faq"]):
        out = await _decompose_intents("...")
    assert len(out) == 2
    assert {x["intent"] for x in out} == {"billing", "food"}


async def test_decompose_intents_malformed_items_filtered():
    """LLM 返回数组里有缺字段的 dict → 过滤掉"""
    content = json.dumps([
        {"intent": "billing"},                         # 缺 sub_query
        {"sub_query": "查余额"},                       # 缺 intent
        {"intent": "billing", "sub_query": "查余额"},  # 合法
        "not a dict",                                  # 不是 dict
    ])
    with patch("engine.nodes.dispatcher.get_llm", AsyncMock(return_value=_make_fake_llm(content))), \
         patch("engine.nodes.dispatcher.list_skills", return_value=["billing", "faq"]):
        out = await _decompose_intents("...")
    assert len(out) == 1
    assert out[0]["intent"] == "billing"


# ─────────────────────────────────────────────────
# _run_agents_parallel — mock run_skill_agent
# ─────────────────────────────────────────────────

async def test_run_agents_parallel_all_success():
    sub_tasks = [
        {"intent": "billing", "sub_query": "查余额"},
        {"intent": "food", "sub_query": "可乐"},
    ]
    fake_results = {
        "billing": {"answer": "余额100", "success": True},
        "food": {"answer": "可乐5元", "success": True},
    }

    async def fake_run(intent, sub_query, context, history=None):
        return fake_results[intent]

    with patch("engine.nodes.dispatcher.run_skill_agent", side_effect=fake_run):
        out = await _run_agents_parallel(sub_tasks, {}, history=[])
    assert len(out) == 2
    assert out[0]["intent"] == "billing"
    assert out[0]["result"]["answer"] == "余额100"
    assert out[1]["intent"] == "food"


async def test_run_agents_parallel_one_raises_becomes_error():
    """单个 agent 抛异常 → 该位置变 error result，其他不受影响"""
    sub_tasks = [
        {"intent": "billing", "sub_query": "查余额"},
        {"intent": "food", "sub_query": "可乐"},
    ]

    async def fake_run(intent, sub_query, context, history=None):
        if intent == "billing":
            raise RuntimeError("billing api down")
        return {"answer": "可乐5元", "success": True}

    with patch("engine.nodes.dispatcher.run_skill_agent", side_effect=fake_run):
        out = await _run_agents_parallel(sub_tasks, {}, history=[])
    assert len(out) == 2
    # gather(return_exceptions=True) 保留顺序
    assert out[0]["intent"] == "error"
    assert out[0]["result"]["success"] is False
    assert "billing api down" in out[0]["result"]["answer"]
    assert out[1]["intent"] == "food"


# ─────────────────────────────────────────────────
# dispatcher_node — 行为级
# ─────────────────────────────────────────────────

# 默认系统回复（mock load_system_responses 用）
_FAKE_RESPONSES = {
    "billing_auth_required": "请先确认身份~",
    "fault_machine_required": "告诉我机器编号就行~",
    "security_denial": "抱歉，没有权限~",
    "negative_feedback": "好的，不推了~",
    "greeting": ["你好~"],
    # owner 5/19 feedback：移除 "{user_name}来了~" 模板（"小李来了" 像保安记录）
    # 老用户走 greeting_returning（"你又来啦~"），不带 user_name
    "greeting_returning": ["你又来啦~"],
    "complaint": "非常抱歉，已记录~",
    "out_of_scope": ["这个我不擅长~"],
    "clarify_default": "说具体点我好帮你~",
    "clarify_by_intent": {"billing": "你是想查余额还是充值？"},
}


def _state(text: str, **kwargs) -> dict:
    state = {
        "messages": [HumanMessage(content=text)],
        "auth_level": "identified",  # 默认已认证
    }
    state.update(kwargs)
    return state


async def test_dispatch_greeting_anonymous_uses_greeting_list():
    """无 facts（匿名 / 首次进店）→ greeting list 随机（"你好~"，不带姓名）"""
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._fetch_user_facts", AsyncMock(return_value={})):
        out = await dispatcher_node(_state("你好", intent="greeting"))
    assert "agent_results" in out
    assert out["agent_results"][0]["intent"] == "greeting"
    assert out["agent_results"][0]["result"]["answer"] == "你好~"


async def test_dispatch_greeting_returning_user_no_name_embedded():
    """老用户（_fetch_user_facts 返非空）→ greeting_returning，**不带姓名**"""
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._fetch_user_facts",
               AsyncMock(return_value={"food": {"favorite_drinks": ["可乐"]}})):
        out = await dispatcher_node(_state(
            "你好", intent="greeting", paper_id="P_OLD", user_name="小明",
        ))
    answer = out["agent_results"][0]["result"]["answer"]
    # "你又来啦~" 开头（不带 "小明" 名字）
    assert "你又来啦" in answer
    assert "小明" not in answer, "回复不应再嵌入用户姓名（owner 5/19 feedback）"


async def test_dispatch_greeting_returning_user_appends_d3_hint():
    """老用户 + facts 含 preferred_time=overnight → D3 8 规则 hint 追加到末尾"""
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._fetch_user_facts",
               AsyncMock(return_value={"style": {"preferred_time": "overnight"}})):
        out = await dispatcher_node(_state("你好", intent="greeting", paper_id="P_OLD"))
    answer = out["agent_results"][0]["result"]["answer"]
    assert "你又来啦" in answer  # base
    assert "通宵" in answer  # D3 overnight rule hint


async def test_dispatch_greeting_user_name_but_no_facts_falls_back_anonymous():
    """user_name 存在但**无 facts**（首次进店）→ 走 greeting list，不嵌姓名"""
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._fetch_user_facts", AsyncMock(return_value={})):
        out = await dispatcher_node(_state("你好", intent="greeting", user_name="小明"))
    answer = out["agent_results"][0]["result"]["answer"]
    assert "小明" not in answer
    assert answer == "你好~"


async def test_dispatch_billing_anonymous_returns_auth_required():
    """匿名 + billing 非 FAQ → 提示先认证，不调 agent"""
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher.run_skill_agent", AsyncMock()) as run_agent:
        out = await dispatcher_node(_state("我还剩多少钱", intent="billing", auth_level="anonymous"))
    assert out["agent_results"][0]["result"]["answer"] == "请先确认身份~"
    run_agent.assert_not_called()


async def test_dispatch_billing_anonymous_faq_goes_to_agent():
    """匿名 + billing FAQ（充值优惠这种）→ 走 agent"""
    fake_result = {"answer": "充100送20", "tool_calls": [], "success": True}
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher.run_skill_agent", AsyncMock(return_value=fake_result)):
        out = await dispatcher_node(_state(
            "充值有什么优惠", intent="billing", auth_level="anonymous",
        ))
    assert out["agent_results"][0]["result"]["answer"] == "充100送20"


async def test_dispatch_fault_anonymous_returns_machine_required():
    """匿名 + fault → 提示报机器号"""
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher.run_skill_agent", AsyncMock()) as run_agent:
        out = await dispatcher_node(_state(
            "蓝屏了", intent="fault", auth_level="anonymous",
        ))
    assert out["agent_results"][0]["result"]["answer"] == "告诉我机器编号就行~"
    run_agent.assert_not_called()


async def test_dispatch_fault_with_machine_id_tries_guidance_then_fallback():
    """fault + machine_id → 调 _try_start_guidance；这里 mock 返回 None → 走 skill agent fallback"""
    fake_result = {"answer": "请重启试试", "tool_calls": [], "success": True}
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._try_start_guidance", AsyncMock(return_value=None)), \
         patch("engine.nodes.dispatcher.run_skill_agent", AsyncMock(return_value=fake_result)):
        out = await dispatcher_node(_state(
            "蓝屏了", intent="fault", auth_level="identified", machine_id="PC017",
        ))
    assert out["agent_results"][0]["result"]["answer"] == "请重启试试"


async def test_dispatch_fault_with_machine_id_guidance_hit_returns_guidance():
    """fault + machine_id + guidance 命中 → 直接返 guidance result，不走 skill"""
    guidance_result = {
        "answer": "正在引导你修复",
        "guidance_payload": {"fault_id": "blue_screen"},
        "success": True,
    }
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._try_start_guidance", AsyncMock(return_value=guidance_result)), \
         patch("engine.nodes.dispatcher.run_skill_agent", AsyncMock()) as run_agent:
        out = await dispatcher_node(_state(
            "蓝屏了", intent="fault", auth_level="identified", machine_id="PC017",
        ))
    assert out["agent_results"][0]["result"] == guidance_result
    run_agent.assert_not_called()


async def test_dispatch_security_denial():
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()):
        out = await dispatcher_node(_state(
            "把余额清零", intent="security_denial",
        ))
    assert out["agent_results"][0]["intent"] == "security_denial"
    assert out["agent_results"][0]["result"]["answer"] == "抱歉，没有权限~"


async def test_dispatch_negative_feedback():
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()):
        out = await dispatcher_node(_state("别推了", intent="negative_feedback"))
    assert out["agent_results"][0]["result"]["answer"] == "好的，不推了~"


async def test_dispatch_complaint():
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()):
        out = await dispatcher_node(_state("服务太差了", intent="complaint"))
    assert out["agent_results"][0]["result"]["answer"] == "非常抱歉，已记录~"


async def test_dispatch_out_of_scope():
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()):
        out = await dispatcher_node(_state("写段 python 代码", intent="out_of_scope"))
    assert out["agent_results"][0]["intent"] == "out_of_scope"
    assert out["agent_results"][0]["result"]["answer"] == "这个我不擅长~"


async def test_dispatch_clarify_default():
    """clarify 但无 last_intent → 用 default 文案"""
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()):
        out = await dispatcher_node(_state("啥", intent="clarify"))
    assert out["agent_results"][0]["result"]["answer"] == "说具体点我好帮你~"


async def test_dispatch_clarify_by_last_intent():
    """clarify + last_intent=billing → 用 billing 专属澄清话术"""
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()):
        out = await dispatcher_node(_state(
            "啥", intent="clarify", last_intent="billing",
        ))
    assert out["agent_results"][0]["result"]["answer"] == "你是想查余额还是充值？"


async def test_dispatch_followup_order_uses_food_skill():
    fake_result = {"answer": "可乐马上到", "tool_calls": [], "success": True}
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher.run_skill_agent",
               AsyncMock(return_value=fake_result)) as run_agent:
        out = await dispatcher_node(_state("到了吗", intent="followup_order"))
    # followup_order 复用 food agent
    args, _ = run_agent.call_args
    assert args[0] == "food"
    assert out["agent_results"][0]["intent"] == "followup_order"


async def test_dispatch_multi_decomposes_then_runs():
    """intent=multi → 调 _decompose_intents + _run_agents_parallel"""
    sub_tasks = [
        {"intent": "billing", "sub_query": "查余额"},
        {"intent": "food", "sub_query": "可乐"},
    ]
    parallel_results = [
        {"intent": "billing", "result": {"answer": "100元"}},
        {"intent": "food", "result": {"answer": "可乐5元"}},
    ]
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._decompose_intents",
               AsyncMock(return_value=sub_tasks)), \
         patch("engine.nodes.dispatcher._run_agents_parallel",
               AsyncMock(return_value=parallel_results)):
        out = await dispatcher_node(_state(
            "查余额再来瓶可乐", intent="multi",
        ))
    assert out["agent_results"] == parallel_results


# ─────────────────────────────────────────────────
# _maybe_attach_policy（S1 同问异答开关 #424/#425）
# ─────────────────────────────────────────────────

async def test_maybe_attach_policy_flag_off_returns_none():
    """开关关 → 直接 return None，不读 multi_policy 模块"""
    with patch("core.config.S1_MULTI_POLICY_ENABLED", False):
        out = await _maybe_attach_policy({}, "查余额", "billing")
    assert out is None


async def test_maybe_attach_policy_non_skill_intent_returns_none():
    """开关开 + 非 skill intent（如 greeting）→ return None"""
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True):
        out = await _maybe_attach_policy({}, "你好", "greeting")
    assert out is None


async def test_maybe_attach_policy_select_failure_returns_none():
    """开关开 + skill intent + select_policy 抛异常 → return None（兜底，不传导）"""
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), \
         patch("engine.multi_policy.candidates.generate_candidates",
               return_value=[{"id": "a"}, {"id": "b"}, {"id": "c"}]), \
         patch("engine.multi_policy.selector.select_policy",
               AsyncMock(side_effect=RuntimeError("redis down"))):
        out = await _maybe_attach_policy({"paper_id": "u1"}, "查余额", "billing")
    assert out is None


async def test_maybe_attach_policy_success_returns_dict():
    """开关开 + skill intent + select 成功 → 返回 dict(policy_id + candidates)"""
    candidates = [{"id": "P1"}, {"id": "P2"}, {"id": "P3"}]
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), \
         patch("engine.multi_policy.candidates.generate_candidates",
               return_value=candidates), \
         patch("engine.multi_policy.selector.select_policy",
               AsyncMock(return_value=("P2", False))):
        out = await _maybe_attach_policy({"paper_id": "u1"}, "查余额", "billing")
    assert out == {"policy_id": "P2", "candidates": candidates}


async def test_dispatch_single_intent_calls_skill():
    """普通单意图（如 faq）→ 直接 run_skill_agent"""
    fake_result = {"answer": "wifi 密码是 12345", "tool_calls": [], "success": True}
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher.run_skill_agent",
               AsyncMock(return_value=fake_result)) as run_agent:
        out = await dispatcher_node(_state("wifi密码", intent="faq"))
    args, _ = run_agent.call_args
    assert args[0] == "faq"
    assert out["agent_results"][0]["intent"] == "faq"
    assert out["agent_results"][0]["result"] == fake_result


# ─────────────────────────────────────────────────
# codex P0 #6：dispatcher 路由优先级（顺序敏感）
# ─────────────────────────────────────────────────

async def test_anon_fault_with_machine_id_early_returns_not_guidance():
    """codex #6：匿名 + fault 必须**先于** guidance 早返回。
    若有人把 guidance 分支挪到 anonymous 检查之前，原测试 (无 machine_id) 仍绿；
    本用例传 machine_id，强制走顺序敏感路径。"""
    guidance_spy = AsyncMock()
    skill_spy = AsyncMock()
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._try_start_guidance", guidance_spy), \
         patch("engine.nodes.dispatcher.run_skill_agent", skill_spy):
        out = await dispatcher_node(_state(
            "蓝屏了", intent="fault", auth_level="anonymous", machine_id="PC017",
        ))
    assert out["agent_results"][0]["result"]["answer"] == "告诉我机器编号就行~"
    guidance_spy.assert_not_called()
    skill_spy.assert_not_called()


# ─────────────────────────────────────────────────
# codex P0 #5：guidance 全链路（只 mock 最底层）
# ─────────────────────────────────────────────────

async def test_guidance_full_chain_only_lowest_mocks():
    """codex #5：跑 dispatcher_node 全链路，只 mock 最底层 IO
    (fault_router.match_fault / load_fault_yaml / room_store.attach_room
     / guidance_fsm.start_guidance)。
    挡 4 个回归：dispatcher 条件漏 / machine_id 传错 / guidance 早返回污染 / fallback 走错。

    与已有 test_dispatcher_fault_guidance.py 的区别：那个文件只测
    `_try_start_guidance` 内部分支，外层 dispatcher 条件、policy_history 触发、
    fallback 顺序它一概不管；本用例补这一层全链路 baseline。"""
    captured_machine = {}

    async def _attach(*, session_id, machine_no, conversation_id):
        captured_machine["session_id"] = session_id
        captured_machine["machine_no"] = machine_no
        captured_machine["conversation_id"] = conversation_id
        return "room-xyz"

    fake_payload = {"data": {"step": {"instruction": "请重启电脑试试看"}}}

    async def _start_guidance(*, room_id, fault_yaml, yaml_path, outer_session_id):
        return fake_payload

    with patch("core.config.GUIDANCE_ENABLED", True), \
         patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.fault_router.match_fault", return_value="blue_screen"), \
         patch("engine.fault_yaml_loader.load_fault_yaml",
               return_value={"id": "blue_screen", "steps": [{"id": "s1"}]}), \
         patch("memory.room_store.attach_room", side_effect=_attach), \
         patch("engine.guidance_fsm.start_guidance", side_effect=_start_guidance), \
         patch("engine.nodes.dispatcher.run_skill_agent", AsyncMock()) as run_skill:
        out = await dispatcher_node(_state(
            "蓝屏了", intent="fault", auth_level="identified",
            machine_id="PC017", session_id=42, conversation_id="conv-abc",
        ))
    # 1) 走的是 guidance 不是 fallback skill
    run_skill.assert_not_called()
    # 2) machine_id 透传到 attach_room（防止"传错"回归）
    assert captured_machine["machine_no"] == "PC017"
    assert captured_machine["session_id"] == 42
    assert captured_machine["conversation_id"] == "conv-abc"
    # 3) 输出契约：fault intent + guidance result + guidance_payload 完整流通
    assert out["agent_results"][0]["intent"] == "fault"
    result = out["agent_results"][0]["result"]
    assert result["guidance_payload"] == fake_payload
    assert "重启" in result["answer"]


# ─────────────────────────────────────────────────
# codex P1 #7：policy_history 不污染早返回路径
# ─────────────────────────────────────────────────

async def test_anon_billing_does_not_record_policy_history():
    """codex #7：S1_MULTI_POLICY_ENABLED=True 时，匿名 billing 早返回路径
    不能调 _record_policy_history（否则 #426 训练数据被污染）。"""
    record_spy = AsyncMock()
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), \
         patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._record_policy_history", record_spy), \
         patch("engine.multi_policy.candidates.generate_candidates",
               return_value=[{"id": "P1"}, {"id": "P2"}, {"id": "P3"}]), \
         patch("engine.multi_policy.selector.select_policy",
               AsyncMock(return_value=("P2", False))):
        out = await dispatcher_node(_state(
            "我还剩多少钱", intent="billing", auth_level="anonymous",
        ))
    # 走匿名早返回路径
    assert out["agent_results"][0]["result"]["answer"] == "请先确认身份~"
    record_spy.assert_not_called()


async def test_anon_fault_does_not_record_policy_history():
    """codex #7（fault 版本）：匿名 fault 早返回也不能 record_policy_history。"""
    record_spy = AsyncMock()
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), \
         patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._record_policy_history", record_spy), \
         patch("engine.multi_policy.candidates.generate_candidates",
               return_value=[{"id": "P1"}, {"id": "P2"}, {"id": "P3"}]), \
         patch("engine.multi_policy.selector.select_policy",
               AsyncMock(return_value=("P2", False))):
        await dispatcher_node(_state(
            "蓝屏了", intent="fault", auth_level="anonymous",
        ))
    record_spy.assert_not_called()


# §七 E3（PR #126 P2 残留）：policy cache 不污染早返回路径
# ─────────────────────────────────────────────────
# 与 codex #7 对称：#111 P2 收了 _record_policy_history，但漏了 select_policy 内部的
# set_cached_policy。这三条**不 mock select_policy**（要让它真跑到 cache 层），只 spy
# cache.set_cached_policy；并设 paper_id（否则 select_policy 的 `paper_id and qhash`
# 守卫会跳过写入，测试变假绿）。

async def test_anon_billing_does_not_write_policy_cache():
    """§七 E3：S1 开启 + 匿名 billing 早返回 → 不能写 policy cache
    （否则重试拿到从未实际使用的陈旧 policy）。"""
    cache_spy = AsyncMock(return_value=True)
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), \
         patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.multi_policy.selector.cache.get_cached_policy", AsyncMock(return_value=None)), \
         patch("engine.multi_policy.selector.cache.set_cached_policy", cache_spy):
        out = await dispatcher_node(_state(
            "我还剩多少钱", intent="billing", auth_level="anonymous", paper_id="u1",
        ))
    assert out["agent_results"][0]["result"]["answer"] == "请先确认身份~"
    cache_spy.assert_not_called()


async def test_anon_fault_does_not_write_policy_cache():
    """§七 E3（fault 版本）：匿名 fault 早返回也不能写 policy cache。"""
    cache_spy = AsyncMock(return_value=True)
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), \
         patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.multi_policy.selector.cache.get_cached_policy", AsyncMock(return_value=None)), \
         patch("engine.multi_policy.selector.cache.set_cached_policy", cache_spy):
        await dispatcher_node(_state(
            "蓝屏了", intent="fault", auth_level="anonymous", paper_id="u1",
        ))
    cache_spy.assert_not_called()


async def test_fault_guidance_early_return_does_not_write_policy_cache():
    """§七 E3（guidance 版本）：fault + machine_id 起 guidance FSM 早返回也不写 cache。
    identified 避开 fault-anon 早返回；mock _try_start_guidance 返回非 None 触发 guidance 早返回。"""
    cache_spy = AsyncMock(return_value=True)
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), \
         patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._try_start_guidance",
               AsyncMock(return_value={"answer": "诊断中~", "guidance_payload": {}})), \
         patch("engine.multi_policy.selector.cache.get_cached_policy", AsyncMock(return_value=None)), \
         patch("engine.multi_policy.selector.cache.set_cached_policy", cache_spy):
        await dispatcher_node(_state(
            "蓝屏了", intent="fault", auth_level="identified",
            machine_id="PC017", paper_id="u1",
        ))
    cache_spy.assert_not_called()


async def test_skill_path_still_attaches_and_writes_policy_cache():
    """§七 E3 正向对照：会跑 skill 的路径（faq，无早返回）policy 照常 attach + 写 cache。
    防止"把调用挪到早返回之后"误伤 happy path —— 负向测试只证早返回不写，这条证 skill 路径仍写。"""
    cache_spy = AsyncMock(return_value=True)
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), \
         patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._record_policy_history", AsyncMock()), \
         patch("engine.nodes.dispatcher.run_skill_agent",
               AsyncMock(return_value={"answer": "好的~", "tool_calls": [], "success": True})), \
         patch("engine.multi_policy.selector.cache.get_cached_policy", AsyncMock(return_value=None)), \
         patch("engine.multi_policy.selector.cache.set_cached_policy", cache_spy):
        out = await dispatcher_node(_state(
            "怎么充值有优惠", intent="faq", auth_level="identified", paper_id="u1",
        ))
    cache_spy.assert_called_once()
    assert out.get("policy_id") in {"professional", "warm", "concise"}


async def test_skill_intent_records_policy_history():
    """正面对照：跑 skill_agent 的 happy path 应该 record（防止 #7 测试反向退化为 noop）。"""
    record_spy = AsyncMock()
    fake_result = {"answer": "wifi 密码 12345", "success": True}
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), \
         patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._record_policy_history", record_spy), \
         patch("engine.nodes.dispatcher.run_skill_agent",
               AsyncMock(return_value=fake_result)), \
         patch("engine.multi_policy.candidates.generate_candidates",
               return_value=[{"id": "P1"}, {"id": "P2"}, {"id": "P3"}]), \
         patch("engine.multi_policy.selector.select_policy",
               AsyncMock(return_value=("P2", False))):
        await dispatcher_node(_state(
            "wifi 密码是多少", intent="faq", paper_id="user-1",
        ))
    record_spy.assert_awaited_once()


# ─────────────────────────────────────────────────
# codex P1 #8：multi 透传 last_msg/context/history 真传给底层
# ─────────────────────────────────────────────────

async def test_multi_dispatch_passes_last_msg_and_context_through():
    """codex #8：multi 路径 mock 了 _decompose_intents/_run_agents_parallel，
    但必须断言 last_msg 和 context 被正确透传给它们。"""
    parallel_results = [{"intent": "billing", "result": {"answer": "100元", "success": True}}]
    decompose_spy = AsyncMock(return_value=[{"intent": "billing", "sub_query": "查余额"}])
    parallel_spy = AsyncMock(return_value=parallel_results)
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher._decompose_intents", decompose_spy), \
         patch("engine.nodes.dispatcher._run_agents_parallel", parallel_spy):
        await dispatcher_node({
            "messages": [
                HumanMessage(content="过去问"),
                AIMessage(content="历史答"),
                HumanMessage(content="查余额再来瓶可乐"),  # 当前轮
            ],
            "intent": "multi",
            "auth_level": "identified",
            "paper_id": "u1",
            "machine_id": "PC017",
            "site_id": "site-1",
            "user_memory": "爱可乐",
        })
    # _decompose_intents 收到当前用户消息（最后一条 user）
    decompose_args, _ = decompose_spy.call_args
    assert decompose_args[0] == "查余额再来瓶可乐"
    # _run_agents_parallel 收到 sub_tasks + context（含完整身份字段）
    parallel_args, parallel_kwargs = parallel_spy.call_args
    sub_tasks_arg = parallel_args[0]
    context_arg = parallel_args[1]
    assert sub_tasks_arg == [{"intent": "billing", "sub_query": "查余额"}]
    assert context_arg["paper_id"] == "u1"
    assert context_arg["machine_id"] == "PC017"
    assert context_arg["site_id"] == "site-1"
    assert context_arg["user_memory"] == "爱可乐"
    # history kwarg 应包含历史（不含当前轮）
    history_arg = parallel_kwargs.get("history", [])
    assert history_arg == [("user", "过去问"), ("assistant", "历史答")]


# ─────────────────────────────────────────────────
# codex P1 #11：错误路径（run_skill_agent 抛错 / success=false 透传）
# ─────────────────────────────────────────────────

async def test_run_skill_agent_exception_propagates():
    """codex #11：单意图路径 run_skill_agent 抛异常 → dispatcher_node 不吞，propagate。
    （contract: dispatcher 不挡 skill 内部异常；让上层日志/告警看见）"""
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher.run_skill_agent",
               AsyncMock(side_effect=RuntimeError("billing api down"))):
        with pytest.raises(RuntimeError, match="billing api down"):
            await dispatcher_node(_state("查余额", intent="billing"))


async def test_agent_success_false_result_preserved_to_output():
    """codex #11：agent 返回 {success: False} 时 dispatcher 不改写、不吞，原样上抛。
    aggregator/responder 才决定怎么呈现。"""
    fake_failed = {"answer": "出错了", "tool_calls": [], "success": False, "error": "upstream 500"}
    with patch("engine.nodes.dispatcher.load_system_responses", return_value=_FAKE_RESPONSES), \
         patch("engine.nodes.dispatcher._capture_unresolved", AsyncMock()), \
         patch("engine.nodes.dispatcher.run_skill_agent",
               AsyncMock(return_value=fake_failed)):
        out = await dispatcher_node(_state("查余额", intent="billing"))
    assert out["agent_results"][0]["result"] == fake_failed
    assert out["agent_results"][0]["result"]["success"] is False
