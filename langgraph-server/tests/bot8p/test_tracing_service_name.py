"""F8b：service.name 按 app 维度（Langfuse trace 归因）。"""
import core.tracing as tracing


def test_service_name_bot8p(monkeypatch):
    monkeypatch.setenv("APP", "bot8p")
    assert tracing._service_name() == "langgraph-bot8p"


def test_service_name_moii(monkeypatch):
    monkeypatch.setenv("APP", "moii")
    assert tracing._service_name() == "langgraph-moii"


def test_service_name_defaults_moii(monkeypatch):
    monkeypatch.delenv("APP", raising=False)
    assert tracing._service_name() == "langgraph-moii"


def test_service_name_empty_env_defaults_moii(monkeypatch):
    monkeypatch.setenv("APP", "")
    assert tracing._service_name() == "langgraph-moii"
