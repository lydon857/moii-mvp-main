"""scripts/verify_memory_sync_version.py 核心校验逻辑的单测。

跑法：pytest tests/test_verify_sync_version.py -v
"""

from __future__ import annotations

import sys
from pathlib import Path

# scripts/ 不在 Python 默认 path 里，手动加
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from verify_memory_sync_version import check_consistency


# ── I1 negative version ─────────────────────────────────


def test_negative_sync_version_flagged():
    facts = [{
        "paper_id": "u1", "category": "a", "key": "k",
        "sync_version": -1, "source_count": 0,
    }]
    issues = check_consistency(facts, {})
    assert any("[I1] NEGATIVE_VERSION" in i for i in issues)


# ── I2 source_count = sync_version + 1 ──────────────────


def test_source_count_match_passes():
    """首次插入：sync_version=0, source_count=1 → 通过。"""
    facts = [{
        "paper_id": "u1", "category": "a", "key": "k",
        "sync_version": 0, "source_count": 1,
    }]
    log_counts = {("u1", "a", "k"): 1}
    issues = check_consistency(facts, log_counts)
    assert issues == []


# ── I3 log count = sync_version + 1 ─────────────────────


def test_log_count_missing_flagged():
    """log_count=0 但 sync_version=2 → 漏插，flagged。"""
    facts = [{
        "paper_id": "u1", "category": "a", "key": "k",
        "sync_version": 2, "source_count": 3,
    }]
    issues = check_consistency(facts, {})   # 空 log_counts
    assert any("[I3] LOG_COUNT_MISMATCH" in i for i in issues)
    assert any("fact_log_rows=0" in i for i in issues)


# ── 多 fact 混合：部分通过 / 部分违反 ────────────────────


def test_mixed_facts_returns_only_violations():
    facts = [
        # OK
        {"paper_id": "u1", "category": "a", "key": "k1",
         "sync_version": 0, "source_count": 1},
        # bad: sync_version 负
        {"paper_id": "u1", "category": "a", "key": "k2",
         "sync_version": -1, "source_count": 0},
        # bad: source_count 不匹配
        {"paper_id": "u2", "category": "b", "key": "k3",
         "sync_version": 1, "source_count": 99},
        # OK
        {"paper_id": "u2", "category": "b", "key": "k4",
         "sync_version": 5, "source_count": 6},
    ]
    log_counts = {
        ("u1", "a", "k1"): 1,
        ("u1", "a", "k2"): 0,
        ("u2", "b", "k3"): 2,
        ("u2", "b", "k4"): 6,
    }
    issues = check_consistency(facts, log_counts)
    # 应只 flag k2（I1 + I3 expected≠actual） + k3（I2）
    assert any("k2" in i for i in issues)
    assert any("k3" in i for i in issues)
    assert all("k1" not in i and "k4" not in i for i in issues)


def test_policy_history_direct_writer_is_ignored():
    """policy_history 由 policy_history.py 直接维护，不走 memory_writer fact_log 不变量。"""
    facts = [{
        "paper_id": "u1", "category": "style", "key": "policy_history",
        "sync_version": 0, "source_count": 10,
    }]
    assert check_consistency(facts, {}) == []

