"""S1 同问异答 — 3 候选生成器（纯函数，不调 LLM）。

为同一 user_message 生成 3 个候选 policy（professional / warm / concise）。
真正的 prompt 切换由 templates.apply_policy 在 skill_loader 边界做。
"""

from __future__ import annotations

from typing import TypedDict

from engine.multi_policy.templates import ALL_POLICY_IDS


class PolicyCandidate(TypedDict):
    policy_id: str
    score_hint: float       # 候选基础打分（selector 按 profile 二次加权）


# selector 在无 profile 信号时的 fallback 权重；近乎均匀，让 profile boost 主导决策
_BASE_SCORES: dict[str, float] = {
    "professional": 0.34,
    "warm": 0.33,
    "concise": 0.33,
}


def generate_candidates(user_message: str) -> list[PolicyCandidate]:
    """固定返回 3 个候选。user_message 当前未用（保留 hook 给未来按问题类型偏置 base score）。"""
    _ = user_message
    return [
        {"policy_id": pid, "score_hint": _BASE_SCORES.get(pid, 0.33)}
        for pid in ALL_POLICY_IDS
    ]
