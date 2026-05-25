"""B16：Ollama → DeepSeek 健康探针。"""
import pytest

import core.llm as llm


@pytest.fixture(autouse=True)
def _reset_cache():
    llm.reset_ollama_cache()
    yield
    llm.reset_ollama_cache()


@pytest.mark.asyncio
async def test_probe_returns_ollama_when_available(monkeypatch):
    async def _ok():
        return True
    monkeypatch.setattr(llm, "_check_ollama", _ok)
    assert await llm._health_probe() == "ollama"


@pytest.mark.asyncio
async def test_probe_falls_back_to_deepseek(monkeypatch):
    async def _down():
        return False
    monkeypatch.setattr(llm, "_check_ollama", _down)
    monkeypatch.setattr(llm, "DEEPSEEK_API_KEY", "sk-test")
    assert await llm._health_probe() == "deepseek"


@pytest.mark.asyncio
async def test_probe_no_deepseek_config_stays_ollama(monkeypatch):
    async def _down():
        return False
    monkeypatch.setattr(llm, "_check_ollama", _down)
    monkeypatch.setattr(llm, "DEEPSEEK_API_KEY", "")
    assert await llm._health_probe() == "ollama"
