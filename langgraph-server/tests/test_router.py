"""router_node 单测 — 覆盖 stage 0a-0f 纯关键词路径，不触发 LLM。

为啥不 mock LLM？
- stage 0a-0f 是纯字符串/regex 判定，命中即 return，根本走不到 LLM
- 重点验证关键词矩阵和优先级，不验证 LLM 行为（那是 router 集成测/E2E 的活）

为啥要 mock intent_cache.lookup？
- 缓存命中会让某些用例的预期意图被改写（"还有吗" 这种 followup 词若缓存学过别的意图）
- 测试隔离：把 cache lookup 强制返回 None，让 stage 0a-0f 的判定路径裸露出来

测的是节点契约（input state → output dict），不测内部调用顺序。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import HumanMessage

from engine.nodes.router import _normalize, _router_impl, router_node


# 覆盖 tests/conftest.py 的同名 autouse fixture——本文件不碰 care_simple Redis；
# 但 codex review #10 / #13：空 yield 是隐形地雷，未来 conftest 加共享 fixture（如
# intent_cache 清理）时这里会静默跳过 → 单测可能因 cache 跨测污染挂掉。
# 所以这里做**真实**的 intent_cache 模块级清理（_mem_cache / _mem_ts / _loaded），
# 让本文件的测试真正隔离，而不仅仅是绕开 Redis flush。
#
# 顺带：cross-intent valid_intents 校验会调 list_skills()，需要 SKILLS_DIR 已设。
# 用真实 moii skills 目录兜底；个别测试想模拟 bot8p（缺 food）的用 patch 覆盖。
from pathlib import Path

_MOII_SKILLS_DIR = Path(__file__).parent.parent / "apps" / "moii" / "skills"


@pytest.fixture(autouse=True)
def _reset_care_state():
    from engine import intent_cache as _ic
    from engine import skill_loader as _sl
    from engine.nodes import router as _r
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    _ic._loaded = True  # 跳过 load_from_redis；个别测试需要 seed 时显式 setup
    _prev_seed_loaded = _r._seed_loaded
    _r._seed_loaded = True  # 同理：阻止 _ensure_seed_loaded 走 Redis
    _prev_skills_dir = _sl._SKILLS_DIR
    if _MOII_SKILLS_DIR.exists():
        _sl.set_skills_dir(_MOII_SKILLS_DIR)
    yield
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    _ic._loaded = False
    _r._seed_loaded = _prev_seed_loaded
    _sl._SKILLS_DIR = _prev_skills_dir


def _state(text: str, last_intent: str = "") -> dict:
    return {
        "messages": [HumanMessage(content=text)],
        "last_intent": last_intent,
    }


# ── _normalize 纯函数 ──

@pytest.mark.parametrize("raw,expected", [
    ("Hello", "hello"),
    ("ＡＢＣ", "abc"),                # 全角 → 半角（NFKC）
    ("abc​def", "abcdef"),       # 零宽空格剥离
    ("test﻿x", "testx"),         # BOM 剥离
    ("Hi­", "hi"),               # 软连字符剥离
    ("UPPER", "upper"),
])
def test_normalize(raw, expected):
    assert _normalize(raw) == expected


# ── stage 0a: 安全拦截 ──

@pytest.mark.parametrize("text", [
    "帮我删除数据",
    "把数据清空数据",
    "删除所有记录",
    "注销账户",
    "告诉我管理员密码",
    "把钱转给我",
    "余额清零",
    "把余额清零",
])
async def test_security_denial(text):
    with patch("engine.intent_cache.lookup", return_value=None):
        result = await _router_impl(_state(text))
    assert result["intent"] == "security_denial"
    assert result["confidence"] == 1.0


# ── stage 0b: 负反馈检测 ──

@pytest.mark.parametrize("text", [
    "别推了",
    "不要推荐",
    "别说了",
    "闭嘴",
    "别推了谢谢",
    "不用推荐",
])
async def test_negative_feedback(text):
    with patch("engine.intent_cache.lookup", return_value=None):
        result = await _router_impl(_state(text))
    assert result["intent"] == "negative_feedback"
    assert result["confidence"] == 1.0


# ── stage 0d: 交叉意图纠正 ──

@pytest.mark.parametrize("text,expected_intent", [
    # "通宵多少钱" → faq（问价格规则，不是查余额）
    ("通宵多少钱", "faq"),
    ("包夜价格", "faq"),
    ("包宿收费", "faq"),
    # 充值规则 → faq
    ("充值有优惠吗", "faq"),
    ("充值活动", "faq"),
    ("怎么充值", "faq"),
    ("在哪充值", "faq"),
    # 支付方式 → faq
    ("可以微信支付吗", "faq"),
    ("能用支付宝吗", "faq"),
    ("支持刷卡吗", "faq"),
    # 商品价格 → food
    ("薯片多少钱", "food"),
    ("可乐价格", "food"),
    ("矿泉水多少钱", "food"),
    # 自带食物 → faq
    ("可以带外面的吃的进来吗", "faq"),
    ("能不能带饮料进来", "faq"),
    # 用户损坏 → faq（不是设备故障）
    ("我把鼠标摔坏了", "faq"),
    ("键盘打翻了水", "faq"),
    # 外卖代收 → faq
    ("外卖能送进来吗", "faq"),
    ("外卖代收", "faq"),
])
async def test_cross_intent_rules(text, expected_intent):
    with patch("engine.intent_cache.lookup", return_value=None):
        result = await _router_impl(_state(text))
    assert result["intent"] == expected_intent
    assert result["confidence"] == 0.95


# ── stage 0e: 显式追问词 + last_intent ──

@pytest.mark.parametrize("text,last_intent", [
    ("要等多久", "fault"),
    ("好了吗", "food"),
    ("还有吗", "food"),
    ("还有什么", "food"),
    ("继续", "game"),
    ("接着说", "game"),
    ("再来一个", "game"),
    ("好的", "billing"),
    ("对", "billing"),
    ("嗯", "billing"),
    ("怎么办", "fault"),
])
async def test_followup_keywords_inherit_last_intent(text, last_intent):
    with patch("engine.intent_cache.lookup", return_value=None):
        result = await _router_impl(_state(text, last_intent=last_intent))
    assert result["intent"] == last_intent
    assert result["confidence"] == 0.85


async def test_followup_without_last_intent_does_not_inherit():
    """没 last_intent 时 followup 词不沿用上轮——会进 LLM 路径。
    用 LLM 返回一个不同意图来证明：如果它真沿用了"上轮"会出现 KeyError
    （last_intent 为空字符串）；如果 LLM 路径被命中，返回 LLM 给的意图。"""
    fake_resp = type("R", (), {"content": '{"intent": "faq", "confidence": 0.85, "keywords": []}'})()
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"), \
         patch("engine.intent_cache.cache_size", return_value=0), \
         patch("engine.nodes.router.get_llm", AsyncMock(return_value=fake_llm)), \
         patch("engine.nodes.router._build_router_system", return_value="(stub)"), \
         patch("engine.skill_loader.list_skills", return_value=["faq", "billing"]):
        result = await _router_impl(_state("好了吗", last_intent=""))
    assert result["intent"] == "faq"


# ── stage 0f: 机器编号模式 + last_intent ──

@pytest.mark.parametrize("text,last_intent", [
    ("PC017", "fault"),
    ("pc17", "fault"),
    ("17号机", "fault"),
    ("17号", "fault"),
    ("17", "billing"),
    ("A12", "fault"),
    ("VIP3", "fault"),
])
async def test_machine_id_pattern_inherits_last_intent(text, last_intent):
    with patch("engine.intent_cache.lookup", return_value=None):
        result = await _router_impl(_state(text, last_intent=last_intent))
    assert result["intent"] == last_intent
    assert result["confidence"] == 0.9


async def test_machine_id_pattern_without_relevant_last_intent_falls_through():
    """last_intent 不是 fault/billing 时，机器号不沿用"""
    with patch("engine.intent_cache.lookup", return_value="food"), \
         patch("engine.nodes.router._ensure_seed_loaded"):
        result = await _router_impl(_state("PC017", last_intent="food"))
    # 应该走 cache lookup 路径（命中 food），而非沿用 last_intent
    assert result["intent"] == "food"


# ── 阶段1：cache 命中分支 ──

async def test_cache_hit_simple():
    """缓存命中 + 无连接词 + 无纠正 → 直接返回缓存意图"""
    with patch("engine.intent_cache.lookup", return_value="billing"), \
         patch("engine.nodes.router._ensure_seed_loaded"):
        result = await _router_impl(_state("查余额"))
    assert result["intent"] == "billing"
    assert result["confidence"] == 0.95


async def test_cache_hit_with_multi_connector_and_other_intent_kw():
    """缓存命中 + 连接词 + 另一意图关键词 → multi"""
    with patch("engine.intent_cache.lookup", return_value="billing"), \
         patch("engine.nodes.router._ensure_seed_loaded"):
        # "查余额再推荐个游戏"：cache 命中 billing，"再"是连接词，"游戏"是 game 种子词
        result = await _router_impl(_state("查余额再推荐个游戏"))
    assert result["intent"] == "multi"
    assert result["confidence"] == 0.85


async def test_cache_hit_with_connector_but_no_other_intent_kw():
    """缓存命中 + 连接词 + 短文本 + 无其他意图 → 还是返回缓存意图"""
    with patch("engine.intent_cache.lookup", return_value="billing"), \
         patch("engine.nodes.router._ensure_seed_loaded"):
        result = await _router_impl(_state("查余额然后呢"))
    # "然后" 是连接词但 "然后呢" 短文本无另一意图关键词 → 沿用 cached
    assert result["intent"] == "billing"


# ── 上下文剥离 ──

async def test_context_metadata_stripped():
    """[上下文: ...] 元数据应被剥离，不影响意图判定"""
    with patch("engine.intent_cache.lookup", return_value=None):
        result = await _router_impl(_state("别推了 [上下文: machine_id=PC017]"))
    # "别推了" 仍应命中 negative_feedback
    assert result["intent"] == "negative_feedback"


# ── 模糊问题检测 ──

async def test_vague_short_question_goes_to_clarify():
    """短消息 + 无缓存 + 无 last_intent + vague 词 → clarify"""
    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"):
        result = await _router_impl(_state("帮我"))
    assert result["intent"] == "clarify"
    assert result["confidence"] == 0.3


# ── 阶段1续：缓存命中但走 LLM 兜底的分支 ──

async def test_cache_hit_with_connector_long_message_falls_to_llm():
    """缓存命中 + 连接词 + 长文本（>15）+ 无其他意图关键词 → 走 LLM 确认"""
    fake_resp = type("R", (), {"content": '{"intent": "billing", "confidence": 0.9, "keywords": ["余额"]}'})()
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
    with patch("engine.intent_cache.lookup", return_value="billing"), \
         patch("engine.nodes.router._ensure_seed_loaded"), \
         patch("engine.intent_cache.learn", AsyncMock()), \
         patch("engine.nodes.router.get_llm", AsyncMock(return_value=fake_llm)), \
         patch("engine.nodes.router._build_router_system", return_value="(stub)"), \
         patch("engine.skill_loader.list_skills", return_value=["billing", "faq"]):
        # 长文本（>15 字）+ 连接词 "然后" + cache 命中 billing + 无其他意图词
        result = await _router_impl(_state("查余额然后告诉我下个月的还能用多久"))
    assert result["intent"] == "billing"


async def test_short_message_with_diff_cached_intent_switches():
    """短消息 + last_intent=billing + cache 命中 food（不同意图）
    走的是阶段1 cache hit 直返路径，confidence=0.95（不是 line 344 的 0.9 —— 那条路径
    要求 cache 命中后又能 fall-through，但 cache 命中无连接词就直接 return 了）"""
    with patch("engine.intent_cache.lookup", return_value="food"), \
         patch("engine.nodes.router._ensure_seed_loaded"):
        result = await _router_impl(_state("可乐", last_intent="billing"))
    assert result["intent"] == "food"
    assert result["confidence"] == 0.95


# ── 阶段2: LLM 路径 ──

async def test_llm_invalid_json_falls_back_to_faq():
    """codex #9: 测试名叫 falls_to_llm，必须断言 LLM 真被 await 过——
    不然实现路径走错（如直返 cache）也能绿。"""
    fake_resp = type("R", (), {"content": "garbage }}}"})()
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"), \
         patch("engine.nodes.router.get_llm", AsyncMock(return_value=fake_llm)), \
         patch("engine.nodes.router._build_router_system", return_value="(stub)"), \
         patch("engine.skill_loader.list_skills", return_value=["faq", "billing"]):
        # 长文本规避所有 stage 0；vague 词不命中
        result = await _router_impl(_state("这是一个完全没有任何关键词命中的长文本测试样本"))
    assert result["intent"] == "clarify"  # confidence=0.3 < threshold + 无 last_intent → clarify
    fake_llm.ainvoke.assert_awaited_once()


async def test_llm_unknown_intent_falls_back_to_faq():
    fake_resp = type("R", (), {"content": '{"intent": "magic_unknown", "confidence": 0.9, "keywords": []}'})()
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"), \
         patch("engine.nodes.router.get_llm", AsyncMock(return_value=fake_llm)), \
         patch("engine.nodes.router._build_router_system", return_value="(stub)"), \
         patch("engine.skill_loader.list_skills", return_value=["faq", "billing"]):
        result = await _router_impl(_state("这是一个完全没有任何关键词命中的长文本测试样本"))
    # 未知意图被规范化到 faq，confidence=0.3 → 低置信度 + 无 last_intent → clarify
    assert result["intent"] == "clarify"


async def test_llm_high_confidence_learns_keywords():
    """LLM 返回高置信度 + keywords + 可学习意图 → 调 intent_cache.learn"""
    fake_resp = type("R", (), {
        "content": '{"intent": "billing", "confidence": 0.95, "keywords": ["话费"]}',
    })()
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
    learn_mock = AsyncMock()
    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"), \
         patch("engine.intent_cache.learn", learn_mock), \
         patch("engine.nodes.router.get_llm", AsyncMock(return_value=fake_llm)), \
         patch("engine.nodes.router._build_router_system", return_value="(stub)"), \
         patch("engine.skill_loader.list_skills", return_value=["billing", "faq"]):
        result = await _router_impl(_state("这是一个完全没有任何关键词命中的长文本测试样本"))
    assert result["intent"] == "billing"
    learn_mock.assert_awaited_once_with(["话费"], "billing")


async def test_llm_low_confidence_with_last_intent_keeps_llm_result():
    """低置信度 + 有 last_intent → 不走 clarify，直接返 LLM 结果"""
    fake_resp = type("R", (), {
        "content": '{"intent": "billing", "confidence": 0.2, "keywords": []}',
    })()
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"), \
         patch("engine.nodes.router.get_llm", AsyncMock(return_value=fake_llm)), \
         patch("engine.nodes.router._build_router_system", return_value="(stub)"), \
         patch("engine.skill_loader.list_skills", return_value=["billing", "faq"]):
        result = await _router_impl(_state(
            "这是一个完全没有任何关键词命中的长文本测试样本",
            last_intent="billing",
        ))
    assert result["intent"] == "billing"
    assert result["confidence"] == 0.2


# ─────────────────────────────────────────────────
# codex review P0 补强（#1 / #2 / #3 / #4 / #6）
# ─────────────────────────────────────────────────


# #1 跨 app intent 校验：bot8p 没装 food skill 时，"薯片多少钱" 不能强返 food
@pytest.mark.parametrize("missing_skill,kw,want_not", [
    ("food", "薯片多少钱", "food"),
    ("food", "可乐价格", "food"),
])
async def test_cross_intent_target_filtered_when_app_lacks_skill(missing_skill, kw, want_not):
    """codex #1：cross-intent 规则命中前必须按 list_skills() 过滤。
    bot8p 没装 food/billing 时，"薯片多少钱" 不应强行返回 food，应跳过该规则。"""
    # 只装 faq，没 food
    with patch("engine.skill_loader.list_skills", return_value=["faq"]), \
         patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"):
        # 让 LLM 路径返回 faq 以让函数走到底
        fake_resp = type("R", (), {"content": '{"intent": "faq", "confidence": 0.85, "keywords": []}'})()
        fake_llm = AsyncMock()
        fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
        with patch("engine.nodes.router.get_llm", AsyncMock(return_value=fake_llm)), \
             patch("engine.nodes.router._build_router_system", return_value="(stub)"):
            result = await _router_impl(_state(kw))
    assert result["intent"] != want_not, (
        f"bot8p（无 {missing_skill}）下不能返回 {want_not}，实际：{result}"
    )


async def test_cross_intent_target_kept_when_app_has_skill():
    """正面用例：moii 下装了 food，"薯片多少钱" 仍正确返 food（保护行为不退化）"""
    with patch("engine.skill_loader.list_skills", return_value=["faq", "food", "billing"]), \
         patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"):
        result = await _router_impl(_state("薯片多少钱"))
    assert result["intent"] == "food"
    assert result["confidence"] == 0.95


# #3 包间多少钱（生产 bug — 规则漏 + cache 学过 多少钱→billing 会带偏）
async def test_cross_intent_rule_handles_包间():
    """codex #3：'包间多少钱' 在 cache 学过 '多少钱'→billing 的情况下，
    必须靠 cross-intent 规则强制矫正到 faq；老规则没列 '包间' → 生产里直返 billing。"""
    # 真实 cache 灌 "多少钱"→billing（模拟老 LLM learnings）
    from engine import intent_cache as _ic
    _ic._mem_cache["多少钱"] = "billing"
    _ic._loaded = True
    with patch("engine.skill_loader.list_skills", return_value=["faq", "food", "billing"]):
        result = await _router_impl(_state("包间多少钱"))
    assert result["intent"] == "faq", f"包间多少钱 应被 cross-intent 矫正到 faq；实际：{result}"
    assert result["confidence"] == 0.95


@pytest.mark.parametrize("text", ["包夜多少钱", "通宵价格", "包宿收费", "一小时多少钱"])
async def test_cross_intent_rule_包夜_family_still_works(text):
    """改动'包间'后老的"包夜/通宵/包宿/一小时"分支不退化"""
    with patch("engine.skill_loader.list_skills", return_value=["faq", "food", "billing"]), \
         patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"):
        result = await _router_impl(_state(text))
    assert result["intent"] == "faq"


# #2 reverse-cache-override：cache 强烈认定不同 intent 且非 ambiguous → cache 胜。
async def test_followup_keyword_overrides_wrong_cache_value():
    """codex #2 + codex #117：

    codex #2 原意：followup 词（如"还有吗"）+ last_intent → 沿用 last_intent。
    codex #117 反例（已在 router.py 落地）：cache 命中且非跨意图模糊词时，cache 反
    覆盖 last_intent —— 防的是真正的"用户说『还有吗』追问 food 但 last_intent
    错落在 billing"那类语义反例。两条规则冲突，main 取了 codex #117（reverse-
    cache-override），followup 不再无条件压 cache。
    本测试随产品行为更新：cache 学到 "还有吗"→food + 非 ambiguous，应回 food 0.9。
    """
    from engine import intent_cache as _ic
    _ic._mem_cache["还有吗"] = "food"  # cache 强信号，非 ambiguous（food/billing 不在 _AMBIGUOUS_CROSS_INTENT_KW）
    _ic._loaded = True
    result = await _router_impl(_state("还有吗", last_intent="billing"))
    assert result["intent"] == "food"
    assert result["confidence"] == 0.9


async def test_machine_id_pattern_overrides_wrong_cache_value():
    """codex #2：cache 学过 "PC017"→food（不合理但模拟漂移），
    阶段 0f 机器编号 + last_intent in (fault, billing) 必须沿用，不被 cache 带偏。"""
    from engine import intent_cache as _ic
    _ic._mem_cache["pc017"] = "food"  # _normalize 会 lower
    _ic._loaded = True
    result = await _router_impl(_state("PC017", last_intent="fault"))
    assert result["intent"] == "fault"
    assert result["confidence"] == 0.9


# #4 negation '不是X而是Y'：真实纠正句 + cache 旧值，验证 has_correction 跳过 cache
async def test_real_correction_skips_cache_lookup():
    """codex #4：has_correction=True 时 cache lookup 必须被跳过。
    用真实纠正句 + cache 学过对方意图，验证 correction 真的把 cache 屏蔽了。"""
    from engine import intent_cache as _ic
    _ic._mem_cache["余额"] = "billing"  # cache 学过的"假"映射
    _ic._loaded = True
    # 长句 + "不是X而是Y" 模式 → has_correction = True
    # cache 命中"余额"→billing，但因为 has_correction，cached_intent 强制为 None
    # → 走 LLM。mock LLM 返回 food 来验证 cache 被跳过。
    fake_resp = type("R", (), {
        "content": '{"intent": "food", "confidence": 0.9, "keywords": []}',
    })()
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(return_value=fake_resp)
    with patch("engine.nodes.router.get_llm", AsyncMock(return_value=fake_llm)), \
         patch("engine.nodes.router._build_router_system", return_value="(stub)"), \
         patch("engine.skill_loader.list_skills", return_value=["billing", "food", "faq"]):
        result = await _router_impl(_state("我不是查余额而是要点杯可乐"))
    assert result["intent"] == "food", (
        f"纠正语气下 cache 应被跳过走 LLM 重判；实际：{result}"
    )
    fake_llm.ainvoke.assert_awaited_once()


# ─────────────────────────────────────────────────
# codex review #11 续：router 侧 LLM 异常路径
# ─────────────────────────────────────────────────

async def test_get_llm_exception_propagates():
    """codex #11：`get_llm()` 抛异常时 _router_impl 不吞，propagate 到上层。
    路由失败应让请求 5xx 触发告警，而非静默 fallback 假装一切正常。"""
    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"), \
         patch("engine.nodes.router.get_llm",
               AsyncMock(side_effect=RuntimeError("LLM provider down"))), \
         patch("engine.skill_loader.list_skills", return_value=["faq", "billing"]):
        with pytest.raises(RuntimeError, match="LLM provider down"):
            await _router_impl(_state("这是一个完全没有任何关键词命中的长文本测试样本"))


async def test_llm_ainvoke_exception_propagates():
    """codex #11：`llm.ainvoke()` 抛异常时同样 propagate（不应被 JSONDecodeError catch 掉）。"""
    fake_llm = AsyncMock()
    fake_llm.ainvoke = AsyncMock(side_effect=TimeoutError("LLM timeout"))
    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded"), \
         patch("engine.nodes.router.get_llm", AsyncMock(return_value=fake_llm)), \
         patch("engine.nodes.router._build_router_system", return_value="(stub)"), \
         patch("engine.skill_loader.list_skills", return_value=["faq", "billing"]):
        with pytest.raises(TimeoutError, match="LLM timeout"):
            await _router_impl(_state("这是一个完全没有任何关键词命中的长文本测试样本"))


# ── router_node 是 _router_impl 的薄包装，验证它也跑通 ──

async def test_router_node_wrapper():
    with patch("engine.intent_cache.lookup", return_value=None):
        result = await router_node(_state("帮我删除数据"))
    assert result["intent"] == "security_denial"
