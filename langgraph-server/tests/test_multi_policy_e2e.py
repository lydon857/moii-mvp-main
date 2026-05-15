"""#425 e2e: profile 驱动的风格 tag 选择 + 二次思考 cache 模型。

- 不同 profile → 自然分化到不同 policy（不靠 rotation）
- profile 演化后 fresh argmax 立即切换（不被 cache 锁死）
- 平局场景 → cache tie-break 避免 cold-start 漂移
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from engine.multi_policy.same_question import hash_question
from engine.nodes.dispatcher import _maybe_attach_policy


class _FakeRedisCache:
    """模拟 24h 持久化：set 后 get 返回值，TTL 不模拟。"""

    def __init__(self):
        self.store: dict[str, str] = {}

    async def get(self, paper_id: str, qhash: str) -> str | None:
        return self.store.get(f"{paper_id}:{qhash}")

    async def set(self, paper_id: str, qhash: str, policy_id: str) -> bool:
        self.store[f"{paper_id}:{qhash}"] = policy_id
        return True


@pytest.mark.asyncio
async def test_e2e_strong_profile_signal_picks_expected_policy():
    """profile 有明确信号 → 该信号对应的 policy 被选中（验证 profile→policy 映射）。

    注：连续多次调用 deterministic 副作用（同 input 同 output）不是目标，是 argmax
    在固定 profile 下的必然结果；profile 一旦演化下次就会切换（见
    test_e2e_first_misjudgment_corrected_after_profile_grows）。
    """
    fake = _FakeRedisCache()
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        side_effect=fake.get,
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        side_effect=fake.set,
    ):
        ctx = {"paper_id": "user-overnight", "user_memory": "用户喜欢通宵打 LOL，老顾客"}
        out = await _maybe_attach_policy(ctx, "今天有什么饮料推荐", "food")
    assert out["policy_id"] == "warm"


@pytest.mark.asyncio
async def test_e2e_different_profiles_pick_different_policies():
    """不同 user × 不同 profile → 同 question 自然分化到不同 policy。"""
    fake = _FakeRedisCache()
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        side_effect=fake.get,
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        side_effect=fake.set,
    ):
        msg = "今天有什么推荐"
        out_overnight = await _maybe_attach_policy(
            {"paper_id": "user-overnight", "user_memory": "用户喜欢通宵打 LOL，老顾客"},
            msg, "food",
        )
        out_new = await _maybe_attach_policy(
            {"paper_id": "user-new", "user_memory": "首次到店的新用户，还没充值"},
            msg, "food",
        )
        out_rush = await _maybe_attach_policy(
            {"paper_id": "user-rush", "user_memory": "用户表示赶时间，要简单的"},
            msg, "food",
        )
    assert out_overnight["policy_id"] == "warm"
    assert out_new["policy_id"] == "professional"
    assert out_rush["policy_id"] == "concise"


@pytest.mark.asyncio
async def test_e2e_first_misjudgment_corrected_after_profile_grows():
    """**关键修复**：第一次 cold-start 判定失误进缓存 → profile 演化后下次 fresh argmax 立即纠正。

    场景：第一次空 profile（tie 随机猜中 professional），缓存 = professional。
    第二次同 question + 长出的 profile 信号"通宵+老顾客" → fresh 应选 warm（强 margin）→ 即便 cache=professional 也要切换。
    """
    fake = _FakeRedisCache()
    msg = "今天有什么推荐"
    qhash = hash_question(msg)  # 直接算 hash 避免反向解析 store key
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        side_effect=fake.get,
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        side_effect=fake.set,
    ):
        # 第一次：空 profile → 平局 → 随机选 1 个 → 缓存
        ctx_cold = {"paper_id": "user-evolve", "user_memory": ""}
        out_first = await _maybe_attach_policy(ctx_cold, msg, "food")
        assert out_first["policy_id"] in {"professional", "warm", "concise"}

        # 直接污染缓存模拟"第一次失误进缓存"（用确定的 qhash，不依赖 store 内部 key 格式）
        await fake.set("user-evolve", qhash, "concise")

        # 第二次：profile 长出 → 通宵老顾客信号 → fresh argmax = warm（应覆盖 cache=concise）
        ctx_warm = {"paper_id": "user-evolve", "user_memory": "用户喜欢通宵打 LOL，老顾客"}
        out_second = await _maybe_attach_policy(ctx_warm, msg, "food")
    assert out_second["policy_id"] == "warm", \
        "profile 有明确信号时 fresh argmax 必须覆盖 cache（不被锁死）"


@pytest.mark.asyncio
async def test_e2e_cold_start_tie_uses_cache_to_avoid_drift():
    """cold-start 无 profile → 平局 → 第一次随机选 + cache → 第二次仍平局走 cache 避免漂移。"""
    fake = _FakeRedisCache()
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True), patch(
        "engine.multi_policy.selector.cache.get_cached_policy",
        side_effect=fake.get,
    ), patch(
        "engine.multi_policy.selector.cache.set_cached_policy",
        side_effect=fake.set,
    ):
        ctx = {"paper_id": "user-cold", "user_memory": ""}
        msg = "推荐"
        out1 = await _maybe_attach_policy(ctx, msg, "food")
        out2 = await _maybe_attach_policy(ctx, msg, "food")
    assert out1["policy_id"] == out2["policy_id"], \
        "无 profile 信号 + 平局场景：cache 应防止随机漂移"


@pytest.mark.asyncio
async def test_e2e_anonymous_user_falls_back_to_base_weights():
    """匿名用户（无 paper_id）→ 不查缓存 / 不写缓存；按 base score 选 → 仍返回合法 policy。"""
    with patch("core.config.S1_MULTI_POLICY_ENABLED", True):
        out = await _maybe_attach_policy({"paper_id": ""}, "推荐一下", "food")
    assert out is not None
    assert out["policy_id"] in {"professional", "warm", "concise"}


@pytest.mark.asyncio
async def test_e2e_disabled_flag_short_circuits():
    """开关关闭 → 不挂 policy，dispatcher 走原单策略。"""
    with patch("core.config.S1_MULTI_POLICY_ENABLED", False):
        out = await _maybe_attach_policy({"paper_id": "x"}, "推荐", "food")
    assert out is None
