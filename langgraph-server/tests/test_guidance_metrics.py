"""W4 F3 (#96) — guidance_metrics 单测"""

from __future__ import annotations

import pytest

from engine import guidance_metrics


@pytest.fixture(autouse=True)
def _reset():
    guidance_metrics.reset_all()
    yield
    guidance_metrics.reset_all()


def test_counter_inc_and_snapshot():
    guidance_metrics.record_session_started("fault-01")
    guidance_metrics.record_session_started("fault-01")
    guidance_metrics.record_session_started("fault-02")

    snap = guidance_metrics.session_started.snapshot()
    by_label = {tuple(s["labels"].items()): s["value"] for s in snap}
    assert by_label[(("fault_id", "fault-01"),)] == 2
    assert by_label[(("fault_id", "fault-02"),)] == 1


def test_counter_unknown_fallback():
    guidance_metrics.record_session_resolved("")
    snap = guidance_metrics.session_resolved.snapshot()
    assert snap[0]["labels"] == {"fault_id": "unknown"}


def test_histogram_observe_and_mean():
    guidance_metrics.record_step_duration("fault-01", "step-1", 10)
    guidance_metrics.record_step_duration("fault-01", "step-1", 20)
    guidance_metrics.record_step_duration("fault-01", "step-2", 5)

    snap = guidance_metrics.step_duration.snapshot()
    by_label = {tuple(s["labels"].items()): s for s in snap}
    s1 = by_label[(("fault_id", "fault-01"), ("step_id", "step-1"))]
    assert s1["count"] == 2
    assert s1["sum"] == 30
    assert s1["mean"] == 15.0
    s2 = by_label[(("fault_id", "fault-01"), ("step_id", "step-2"))]
    assert s2["mean"] == 5.0


def test_histogram_ignores_negative_duration():
    guidance_metrics.record_step_duration("fault-01", "step-1", -5)
    snap = guidance_metrics.step_duration.snapshot()
    assert snap == []


def test_livekit_session_duration_records():
    guidance_metrics.record_livekit_session_duration("room-x", 120.5)
    snap = guidance_metrics.livekit_session_duration.snapshot()
    assert snap[0]["count"] == 1
    assert snap[0]["mean"] == pytest.approx(120.5)


def test_snapshot_all_returns_six_metrics():
    snap = guidance_metrics.snapshot_all()
    assert "guidance_session_started" in snap
    assert "guidance_session_resolved" in snap
    assert "guidance_session_escalated" in snap
    assert "guidance_session_timeout" in snap
    assert "guidance_step_duration_sec" in snap
    assert "livekit_session_duration_sec" in snap
    assert isinstance(snap["snapshot_at"], int)


def test_reset_all_clears_state():
    guidance_metrics.record_session_started("f1")
    guidance_metrics.record_step_duration("f1", "s1", 10)
    guidance_metrics.reset_all()
    assert guidance_metrics.session_started.snapshot() == []
    assert guidance_metrics.step_duration.snapshot() == []
