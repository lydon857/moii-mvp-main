"""3 个 prompt 风格模板 — 每个 policy_id 对应一段拼到 skill prompt 前的 prefix。

候选数固定 3 个：professional / warm / concise，由 selector 按 user_facts 选 1。
"""

from __future__ import annotations


POLICY_PROFESSIONAL = "professional"
POLICY_WARM = "warm"
POLICY_CONCISE = "concise"

ALL_POLICY_IDS: tuple[str, ...] = (POLICY_PROFESSIONAL, POLICY_WARM, POLICY_CONCISE)


# 用括弧旁注式自然语言（不用 [指令] 标签式 + 命令式动词），避免小模型把 prefix 误识别为
# user message 并回"明白了我会严格按..."这种 acknowledgement 串台。
# 重要：用"对此用户" / "这位用户"自然引用语境，让 LLM 当成 persona context 而非分离指令。
_PROMPT_PREFIX: dict[str, str] = {
    POLICY_PROFESSIONAL: (
        "（对这位用户保持专业冷静的语气：先给结论再给依据，避免感叹号与口语词）\n\n"
    ),
    POLICY_WARM: (
        '（对这位用户保持热情亲切的语气：多用「~」「哦」「哈」等口语词，像店里熟人）\n\n'
    ),
    POLICY_CONCISE: (
        "（对这位用户保持极简回答：单回复一般 ≤ 60 字，只给关键事实，不寒暄不修饰）\n\n"
    ),
}


def is_valid_policy(policy_id: str) -> bool:
    return policy_id in _PROMPT_PREFIX


def apply_policy(system_prompt: str, policy_id: str | None) -> str:
    """把 policy 风格 prefix 拼到 skill system_prompt 前。

    policy_id 为 None 或非法 → 原样返回（不开 S1 时的兜底路径）。
    """
    if not policy_id or policy_id not in _PROMPT_PREFIX:
        return system_prompt
    return _PROMPT_PREFIX[policy_id] + system_prompt


def get_prefix(policy_id: str) -> str:
    """给 selector / debug 看的纯 prefix（不拼 skill）。"""
    return _PROMPT_PREFIX.get(policy_id, "")
