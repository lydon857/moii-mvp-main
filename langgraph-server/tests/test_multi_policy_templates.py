"""#424 multi_policy.templates 单测。"""

from engine.multi_policy.templates import (
    ALL_POLICY_IDS,
    POLICY_CONCISE,
    POLICY_PROFESSIONAL,
    POLICY_WARM,
    apply_policy,
    get_prefix,
    is_valid_policy,
)


def test_all_policy_ids_size():
    assert len(ALL_POLICY_IDS) == 3
    assert set(ALL_POLICY_IDS) == {POLICY_PROFESSIONAL, POLICY_WARM, POLICY_CONCISE}


def test_apply_policy_prefixes_skill_prompt():
    base = "你是网吧 food skill。"
    out = apply_policy(base, POLICY_WARM)
    assert out.endswith(base)
    # prefix 应描述当前 user 的风格（避免命令式让 LLM 误识别为 instruction）
    assert "热情" in out
    assert out.startswith("（")  # 括弧旁注式，不是 [指令] 标签式


def test_apply_policy_none_returns_base():
    base = "skill prompt"
    assert apply_policy(base, None) == base


def test_apply_policy_invalid_returns_base():
    """非法 policy_id 走兜底（与 None 一致）— 不抛异常。"""
    assert apply_policy("base", "unknown_xxx") == "base"


def test_is_valid_policy():
    for pid in ALL_POLICY_IDS:
        assert is_valid_policy(pid)
    assert not is_valid_policy("")
    assert not is_valid_policy("bogus")


def test_get_prefix_returns_empty_for_invalid():
    assert get_prefix("bogus") == ""
    assert get_prefix(POLICY_PROFESSIONAL) != ""


def test_three_policies_produce_distinct_prefixes():
    """风格 prefix 必须互不相同 — 否则同问异答语义崩盘。"""
    prefixes = {get_prefix(p) for p in ALL_POLICY_IDS}
    assert len(prefixes) == 3
