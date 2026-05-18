"""router 阶段 0e reverse-cache-override 防御单测。

防御历史 bug：feature 分支曾把 "多少钱" 这类泛化 kw 加进 _FOLLOWUP_KW，导致
last_intent=food 时用户问 "我还有多少钱" 被错路由到 food。

本防御逻辑：follow-up kw 命中但 cache 强烈认定**不同** intent → 走 cache，不沿用 last_intent。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import HumanMessage

from engine.nodes.router import _router_impl


def _state(message: str, last_intent: str = "") -> dict:
    return {
        "messages": [HumanMessage(content=message)],
        "last_intent": last_intent,
        "paper_id": "test-paper",
    }


@pytest.fixture
def _patch_seed_load():
    """跳过 Redis seed 加载 + mock list_skills（5/15 main merge 后 router 在
    cross-intent 段调 list_skills() 需要 SKILLS_DIR env；测试环境无设置 → mock）。"""
    with patch(
        "engine.nodes.router._ensure_seed_loaded",
        new=AsyncMock(return_value=None),
    ), patch(
        "engine.skill_loader.list_skills",
        return_value=["food", "game", "fault", "faq", "billing"],
    ):
        yield


@pytest.mark.asyncio
async def test_followup_kw_with_cache_disagreement_overrides_to_cache(_patch_seed_load):
    """缓存强烈认定别的 intent → 覆盖 last_intent 沿用。

    构造场景：last_intent=food + "对" follow-up kw + 缓存说 billing → 应走 billing。
    """
    with patch(
        "engine.intent_cache.lookup",
        return_value="billing",
    ):
        result = await _router_impl(_state("对，我还有多少钱", last_intent="food"))
    assert result["intent"] == "billing", \
        f"cache=billing 应覆盖 last_intent=food，实际 {result['intent']}"
    assert result["confidence"] == 0.9


@pytest.mark.asyncio
async def test_followup_kw_with_cache_agreement_sticks_to_last_intent(_patch_seed_load):
    """cache 跟 last_intent 一致 → 正常沿用 last_intent。"""
    with patch(
        "engine.intent_cache.lookup",
        return_value="food",
    ):
        result = await _router_impl(_state("对，再来一份", last_intent="food"))
    assert result["intent"] == "food"
    assert result["confidence"] == 0.85


@pytest.mark.asyncio
async def test_followup_kw_with_empty_cache_sticks_to_last_intent(_patch_seed_load):
    """cache 没命中 → 走原有 follow-up 路径，沿用 last_intent。"""
    with patch(
        "engine.intent_cache.lookup",
        return_value=None,
    ):
        result = await _router_impl(_state("对，再来一份", last_intent="food"))
    assert result["intent"] == "food"
    assert result["confidence"] == 0.85


@pytest.mark.asyncio
async def test_followup_kw_with_correction_skips_reverse_check(_patch_seed_load):
    """纠正语气场景（'我说的是 X'）→ 不走 reverse-check，避免被 cache 误覆盖。

    has_correction=True 时 follow-up 路径仍沿用 last_intent，因为用户正在显式纠正语义。
    """
    # 强纠正词 "我说的是" + 长度 > 6 → has_correction=True
    # 同时命中 "对" follow-up kw（"对" 在 "对了我说的是" 中）
    with patch(
        "engine.intent_cache.lookup",
        return_value="billing",
    ) as lookup_mock:
        # 构造同时含 follow-up kw "对" 和 correction phrase
        result = await _router_impl(_state("对了，我说的是上次那个游戏", last_intent="food"))
    # has_correction 阶段拦截，不走 reverse-check（lookup 不应被调用）
    # 注意：has_correction 在 0c 设置后，0e 内部 if not has_correction 跳过 cache lookup
    # 所以 lookup_mock 不被调用；intent 仍为 last_intent
    assert result["intent"] == "food"
    assert result["confidence"] == 0.85
    lookup_mock.assert_not_called()


@pytest.mark.asyncio
async def test_no_followup_kw_match_falls_through_to_cache(_patch_seed_load):
    """query 不含任何 _FOLLOWUP_KW → 不进 0e 路径，正常走 cache lookup（阶段 1）。

    验证我的修改没破坏 stage 0e 跳过路径。
    """
    with patch(
        "engine.intent_cache.lookup",
        return_value="billing",
    ):
        # "我的余额还有多少" 不含任何 _FOLLOWUP_KW
        result = await _router_impl(_state("我的余额还有多少", last_intent="food"))
    # 走 stage 1 cache lookup → billing
    assert result["intent"] == "billing"


# ── Codex review #117 P2: ambiguous kw 反检（"对，那个套餐" food 上下文不应飘 billing） ──

@pytest.mark.asyncio
async def test_ambiguous_taocan_in_food_context_keeps_last_intent(_patch_seed_load):
    """codex 报告的精确例子：
    last_intent=food + "对，那个套餐" + cache(套餐)→billing → 应保持 food 不覆盖。

    原 bug：reverse-cache-override 看 cache=billing 强行返回 billing →
    food 多轮订餐流被打断。"""
    with patch(
        "engine.intent_cache.lookup",
        return_value="billing",
    ):
        result = await _router_impl(_state("对，那个套餐", last_intent="food"))
    assert result["intent"] == "food", \
        "food 上下文里'套餐'是 ambiguous kw，不应覆盖到 billing"


@pytest.mark.asyncio
async def test_ambiguous_baoye_in_food_context_keeps_last_intent(_patch_seed_load):
    """同例：'包夜' 在 food（"通宵零食"）和 billing（包夜套餐）都用 → 不覆盖"""
    with patch(
        "engine.intent_cache.lookup",
        return_value="billing",
    ):
        result = await _router_impl(_state("对，问下包夜", last_intent="food"))
    assert result["intent"] == "food"


@pytest.mark.asyncio
async def test_strong_billing_signal_still_overrides_from_food(_patch_seed_load):
    """不破坏原修复：last_intent=food + "对，我还有多少钱"（强 billing 信号）
    → 仍走 cache override 到 billing。"""
    with patch(
        "engine.intent_cache.lookup",
        return_value="billing",
    ):
        result = await _router_impl(_state("对，我还有多少钱", last_intent="food"))
    assert result["intent"] == "billing", \
        "'多少钱' 不在 ambiguous kw 里，reverse override 仍应生效"
    assert result["confidence"] == 0.9


def test_is_ambiguous_override_helper():
    """单元测 helper：仅在跨 intent 模糊词上才返 True"""
    from engine.nodes.router import _is_ambiguous_override

    # food + override=billing + 含"套餐" → True (ambiguous)
    assert _is_ambiguous_override("对，那个套餐", "food", "billing") is True
    assert _is_ambiguous_override("对，问下包夜", "food", "billing") is True
    # food + override=billing + 强 billing 信号 → False (不模糊)
    assert _is_ambiguous_override("对，我还有多少钱", "food", "billing") is False
    # 其他 intent 组合：当前 ambig_map 未配置 → False
    assert _is_ambiguous_override("any text", "billing", "food") is False
    assert _is_ambiguous_override("any text", "game", "billing") is False


def test_is_ambiguous_override_strong_signals_win():
    """review #117 P1（5/18 feiyu）：ambiguous kw 命中但强信号词同时命中 → 不模糊。

    避免明确 billing 问法（"对，充值套餐多少钱"）被 ambiguous 反检误拦留在 food。
    """
    from engine.nodes.router import _is_ambiguous_override

    # ambiguous "套餐" + 强信号 "充值"+"多少钱" → False（让 override 生效）
    assert _is_ambiguous_override("对，充值套餐多少钱", "food", "billing") is False
    # ambiguous "包夜" + 强信号 "多少钱" → False
    assert _is_ambiguous_override("对，包夜多少钱", "food", "billing") is False
    # ambiguous "时长" + "套餐" + 强信号 "余额" → False
    assert _is_ambiguous_override("对，时长套餐余额多少", "food", "billing") is False
    # ambiguous "充" + 强信号 "账单" → False
    assert _is_ambiguous_override("对，充的账单还有", "food", "billing") is False
    # 边界：纯 ambiguous 无强信号 → True（原 #117 设计保持）
    assert _is_ambiguous_override("对，那个套餐还有吗", "food", "billing") is True


@pytest.mark.asyncio
async def test_router_strong_billing_signal_overrides_food_cache(_patch_seed_load):
    """E2E（review #117 P1 修复）：last_intent=food，user "对，充值套餐多少钱"
    虽含 ambiguous "套餐" 但同时含强信号 "充值"+"多少钱" → 走 cache override 到 billing。"""
    with patch(
        "engine.intent_cache.lookup",
        return_value="billing",
    ):
        result = await _router_impl(_state("对，充值套餐多少钱", last_intent="food"))
    assert result["intent"] == "billing", \
        "强 billing 信号（充值 + 多少钱）应让 cache override 真生效，不被 ambiguous '套餐' 误拦"
    assert result["confidence"] == 0.9


@pytest.mark.asyncio
async def test_router_strong_billing_taocan_yue_overrides(_patch_seed_load):
    """E2E：last_intent=food + "对，套餐余额多少" → billing。

    "套餐" ambiguous，但 "余额" 是强 billing 信号。不撞 cross-intent rule
    （通宵/包夜+多少钱→faq）的纯 ambiguous + 强信号场景。
    """
    with patch(
        "engine.intent_cache.lookup",
        return_value="billing",
    ):
        result = await _router_impl(_state("对，套餐余额多少", last_intent="food"))
    assert result["intent"] == "billing"


@pytest.mark.asyncio
async def test_router_strong_billing_shichang_yue_overrides(_patch_seed_load):
    """E2E：last_intent=food + "对，时长套餐余额多少" → billing（时长+套餐ambiguous 但"余额"强信号）"""
    with patch(
        "engine.intent_cache.lookup",
        return_value="billing",
    ):
        result = await _router_impl(_state("对，时长套餐余额多少", last_intent="food"))
    assert result["intent"] == "billing"
