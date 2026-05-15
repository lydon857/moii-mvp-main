"""#424 candidates 生成器单测。"""

from engine.multi_policy.candidates import generate_candidates
from engine.multi_policy.templates import ALL_POLICY_IDS


def test_generate_candidates_returns_three():
    out = generate_candidates("今天有啥推荐")
    assert len(out) == 3


def test_generate_candidates_covers_all_policies():
    out = generate_candidates("anything")
    assert {c["policy_id"] for c in out} == set(ALL_POLICY_IDS)


def test_generate_candidates_has_required_fields():
    out = generate_candidates("foo")
    for c in out:
        assert "policy_id" in c
        assert "score_hint" in c
        assert 0 < c["score_hint"] <= 1.0


def test_generate_candidates_empty_message_still_returns_three():
    """空消息也要返回 3 候选 — selector 不该被迫处理 empty list。"""
    assert len(generate_candidates("")) == 3
