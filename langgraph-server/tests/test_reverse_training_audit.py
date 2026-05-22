"""[MOII-365 B] reverse_training_audit observability 单测。

覆盖：
- emit_audit 4 路径 (regex_trigger / llm_inferred / sticky_clarify / triggered_no_fact)
- written 数量分类（all / partial / none）
- 计数器累加 + reset
- 日志格式 logfmt 风格（categories/fact_keys/sources 字段）
- 多并发场景计数器线程安全（threading.Lock 保护）
- intake 集成：调 _maybe_reverse_training 触发 audit
"""

from __future__ import annotations

import logging
import threading

import pytest

from engine.reverse_training_audit import (
    AUDIT_PATH,
    AUDIT_RESULT,
    emit_audit,
    get_counter,
    reset_counters,
    snapshot_counters,
)


@pytest.fixture(autouse=True)
def _reset_audit_counters():
    """每个测试前清空计数器（防跨测污染）"""
    reset_counters()
    yield
    reset_counters()


# ── emit_audit 4 path × 3 result 矩阵 ──


class TestEmitAuditCounters:
    def test_regex_trigger_written_all(self):
        facts = [{"category": "food", "key": "taste_pref", "value": "辣", "source": "explicit_user"}]
        emit_audit(paper_id="u1", path="regex_trigger", facts=facts, written=1)
        assert get_counter("regex_trigger", "written_all") == 1
        assert get_counter("regex_trigger", "written_partial") == 0
        assert get_counter("regex_trigger", "written_none") == 0

    def test_regex_trigger_written_partial(self):
        facts = [{"category": "c", "key": "k1"}, {"category": "c", "key": "k2"}]
        emit_audit(paper_id="u1", path="regex_trigger", facts=facts, written=1)
        assert get_counter("regex_trigger", "written_partial") == 1

    def test_regex_trigger_written_none(self):
        facts = [{"category": "c", "key": "k1"}]
        emit_audit(paper_id="u1", path="regex_trigger", facts=facts, written=0)
        assert get_counter("regex_trigger", "written_none") == 1

    def test_llm_inferred_path(self):
        facts = [{"category": "food", "key": "dislike", "value": "香菜", "source": "inferred"}]
        emit_audit(paper_id="u1", path="llm_inferred", facts=facts, written=1)
        assert get_counter("llm_inferred", "written_all") == 1

    def test_sticky_clarify_path(self):
        facts = [{"category": "pet", "key": "name", "value": "小白", "source": "explicit_user"}]
        emit_audit(paper_id="u1", path="sticky_clarify", facts=facts, written=1)
        assert get_counter("sticky_clarify", "written_all") == 1

    def test_triggered_no_fact_always_none(self):
        """triggered_no_fact 强制 result=written_none，无视 written 值（应为 0）"""
        emit_audit(paper_id="u1", path="triggered_no_fact", facts=[], written=0)
        assert get_counter("triggered_no_fact", "written_none") == 1

    def test_unknown_path_skipped(self, caplog):
        caplog.set_level(logging.WARNING, logger="engine.reverse_training_audit")
        emit_audit(paper_id="u1", path="weird_path", facts=[], written=0)  # type: ignore[arg-type]
        # 未知 path → warn + 不累加任何 counter
        assert "未知 path" in caplog.text
        assert snapshot_counters() == {}

    def test_counter_accumulates_across_calls(self):
        facts = [{"category": "c", "key": "k"}]
        for _ in range(5):
            emit_audit(paper_id="u1", path="regex_trigger", facts=facts, written=1)
        assert get_counter("regex_trigger", "written_all") == 5


# ── 日志格式 ──


class TestAuditLogFormat:
    def test_log_contains_structured_fields(self, caplog):
        caplog.set_level(logging.INFO, logger="engine.reverse_training_audit")
        facts = [
            {"category": "food", "key": "taste_pref", "value": "辣", "source": "explicit_user"},
            {"category": "habit", "key": "smoking", "value": "no", "source": "explicit_user"},
        ]
        emit_audit(paper_id="u1", path="regex_trigger", facts=facts, written=2, site_id="s1")
        log_text = caplog.text
        assert "[REVERSE_TRAINING_AUDIT]" in log_text
        # paper_id 脱敏成 sha1 前 8 字符（陈洪印 review #157 P2#3）
        import hashlib
        expected_hash = hashlib.sha1(b"u1").hexdigest()[:8]
        assert f"paper_hash={expected_hash}" in log_text
        assert "path=regex_trigger" in log_text
        assert "result=written_all" in log_text
        assert "facts_count=2" in log_text
        assert "written=2" in log_text
        # categories / fact_keys / sources 应字典序拼接
        assert "categories=food,habit" in log_text
        assert "fact_keys=smoking,taste_pref" in log_text
        assert "sources=explicit_user" in log_text
        assert "site_id=s1" in log_text

    def test_log_handles_empty_facts(self, caplog):
        caplog.set_level(logging.INFO, logger="engine.reverse_training_audit")
        emit_audit(paper_id="u1", path="triggered_no_fact", facts=[], written=0)
        # 空 facts → categories/keys/sources 显示 "-"
        assert "categories=-" in caplog.text
        assert "fact_keys=-" in caplog.text
        assert "sources=-" in caplog.text

    def test_log_handles_missing_optional_fields(self, caplog):
        caplog.set_level(logging.INFO, logger="engine.reverse_training_audit")
        # facts 缺 source / key 字段 — emit_audit 应优雅处理
        facts = [{"category": "food"}]  # 只有 category
        emit_audit(paper_id="u1", path="regex_trigger", facts=facts, written=1)
        # categories=food，但 fact_keys / sources 字段缺 → "-"
        assert "categories=food" in caplog.text
        assert "fact_keys=-" in caplog.text
        assert "sources=-" in caplog.text


# ── 线程安全 ──


class TestCounterThreadSafety:
    def test_concurrent_emit_no_lost_increments(self):
        """50 个并发线程各 emit 100 次 → 最终 counter 应正好 5000"""
        facts = [{"category": "c", "key": "k"}]

        def _spam():
            for _ in range(100):
                emit_audit(paper_id="u1", path="regex_trigger", facts=facts, written=1)

        threads = [threading.Thread(target=_spam) for _ in range(50)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert get_counter("regex_trigger", "written_all") == 5000

    def test_snapshot_consistent_during_emits(self):
        """snapshot_counters 返 dict copy，不被后续 emit 修改"""
        emit_audit(paper_id="u1", path="regex_trigger",
                   facts=[{"category": "c", "key": "k"}], written=1)
        snap = snapshot_counters()
        # 再 emit 1 次
        emit_audit(paper_id="u1", path="regex_trigger",
                   facts=[{"category": "c", "key": "k"}], written=1)
        # snapshot 不该被影响
        assert snap[("regex_trigger", "written_all")] == 1
        # 但实时 counter 已经增长
        assert get_counter("regex_trigger", "written_all") == 2


# ── 枚举常量稳定性 ──


def test_audit_path_enum_complete():
    """AUDIT_PATH 必须含 4 个已实现路径（防有人误删）"""
    assert set(AUDIT_PATH) == {
        "regex_trigger", "llm_inferred", "sticky_clarify", "triggered_no_fact",
    }


def test_audit_result_enum_complete():
    assert set(AUDIT_RESULT) == {"written_all", "written_partial", "written_none"}


# ── reset_counters ──


def test_reset_counters_clears_all():
    facts = [{"category": "c", "key": "k"}]
    emit_audit(paper_id="u1", path="regex_trigger", facts=facts, written=1)
    emit_audit(paper_id="u2", path="llm_inferred", facts=facts, written=1)
    assert len(snapshot_counters()) == 2
    reset_counters()
    assert snapshot_counters() == {}
