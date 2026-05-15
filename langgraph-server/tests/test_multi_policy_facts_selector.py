"""#425 selector profile 驱动：user_memory 关键词加权 → 不同 profile 自然分化到不同 policy。"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from engine.multi_policy.candidates import generate_candidates
from engine.multi_policy.selector import _argmax, _compute_weights, select_policy


def test_compute_weights_no_memory_returns_base_score_hints():
    cands = generate_candidates("foo")
    weights = _compute_weights(cands, "")
    assert set(weights.keys()) == {"professional", "warm", "concise"}
    # base score_hints 接近均匀（max - min < 0.05）
    assert max(weights.values()) - min(weights.values()) < 0.05


def test_compute_weights_overnight_boosts_warm():
    cands = generate_candidates("foo")
    w = _compute_weights(cands, "用户喜欢通宵打游戏，常常深夜下单")
    assert w["warm"] > w["professional"]
    assert w["warm"] > w["concise"]


def test_compute_weights_new_user_boosts_professional():
    cands = generate_candidates("foo")
    w = _compute_weights(cands, "首次到店的新用户，还没充值")
    assert w["professional"] > w["warm"]
    assert w["professional"] > w["concise"]


def test_compute_weights_rushed_boosts_concise():
    cands = generate_candidates("foo")
    w = _compute_weights(cands, "用户表示赶时间，要简单的推荐")
    assert w["concise"] > w["warm"]


def test_argmax_breaks_ties_randomly():
    weights = {"a": 0.5, "b": 0.5, "c": 0.3}
    picks = {_argmax(weights) for _ in range(40)}
    # 40 次抽样，a 和 b 都应至少被选中过 1 次（漏选概率 ≈ 2^-40，可忽略）
    assert "a" in picks
    assert "b" in picks
    assert "c" not in picks


def test_argmax_empty_dict_returns_professional():
    assert _argmax({}) == "professional"


@pytest.mark.asyncio
async def test_select_policy_uses_memory_for_weighting():
    """无缓存命中：profile 关键词加权 → 期望风格胜出。"""
    cands = generate_candidates("有啥推荐")
    with patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        AsyncMock(return_value=None),
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        AsyncMock(return_value=True),
    ):
        chosen, hit = await select_policy(
            "paper-1", "foo", cands, user_memory="用户喜欢通宵打 LOL，老顾客"
        )
    assert chosen == "warm"  # 通宵 + 老顾客 → warm 双重加成
    assert hit is False


@pytest.mark.asyncio
async def test_strong_profile_overrides_stale_cache():
    """**关键修复**：缓存里的旧 policy 即使存在，profile 明确信号时 fresh argmax 必须覆盖它。

    解决用户提出的"第一次判定失误进缓存 → 下次同问题不二次思考"问题。
    """
    cands = generate_candidates("有啥推荐")
    with patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        AsyncMock(return_value="warm"),  # 旧缓存 = warm
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        AsyncMock(return_value=True),
    ):
        chosen, hit = await select_policy(
            "paper-1", "foo", cands, user_memory="首次到店的新用户"  # 强信号 → professional
        )
    assert chosen == "professional", "strong profile 必须覆盖 cache"
    assert hit is False  # 用的是 fresh，不是 cache
