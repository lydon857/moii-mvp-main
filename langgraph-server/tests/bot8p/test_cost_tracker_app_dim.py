"""F8a：cost_tracker 按 app 维度切成本。"""
import core.cost_tracker as ct


def test_tracker_carries_app_from_env(monkeypatch):
    monkeypatch.setenv("APP", "bot8p")
    tracker = ct.start_tracking(conversation_id="c1")
    try:
        assert tracker.app == "bot8p"
        assert tracker.to_dict()["app"] == "bot8p"
    finally:
        ct.finish_tracking()


def test_tracker_app_defaults_when_env_missing(monkeypatch):
    monkeypatch.delenv("APP", raising=False)
    tracker = ct.start_tracking(conversation_id="c2")
    try:
        assert tracker.app == "moii"
        assert tracker.to_dict()["app"] == "moii"
    finally:
        ct.finish_tracking()


def test_tracker_app_defaults_when_env_empty(monkeypatch):
    monkeypatch.setenv("APP", "")
    tracker = ct.start_tracking(conversation_id="c3")
    try:
        assert tracker.app == "moii"
        assert tracker.to_dict()["app"] == "moii"
    finally:
        ct.finish_tracking()
