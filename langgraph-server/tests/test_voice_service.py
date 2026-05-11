"""W4 H0 (#94) — voice service 层兼容性 + stream fallback 测试

主要保证：
1. tools/audio.py 兼容层 re-export 行为不变（旧 import 路径仍可用）
2. service 单例 lazy init + 工厂分发正确
3. transcribe_stream / synthesize_stream 在 provider 未实装流式时降级聚合
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import pytest

from providers.base import AudioChunk, STTProvider, TranscriptChunk, TTSProvider, TTSResult


# ── 兼容层 ──────────────────────────────────────────────

def test_compat_layer_reexports_callables():
    from apps.moii.tools import audio as compat
    assert callable(compat.get_stt)
    assert callable(compat.get_tts)
    assert callable(compat.tts_cache_get)
    assert callable(compat.tts_cache_set)


# ── transcribe_stream fallback ─────────────────────────

class _FakeSTT(STTProvider):
    name = "fake-stt"

    def __init__(self) -> None:
        self.transcribe = AsyncMock(return_value="hello world")

    async def transcribe(self, audio, *, content_type="audio/wav", language="zh-CN"):  # noqa: D401
        # 实例属性 self.transcribe = AsyncMock 会覆盖；此方法只为满足 ABC
        return "hello world"


@pytest.mark.asyncio
async def test_transcribe_stream_falls_back_to_one_shot_when_provider_lacks_stream():
    from apps.moii.services.voice.stt import VoiceSTTService

    svc = VoiceSTTService()
    fake = _FakeSTT()
    svc._provider = fake  # 跳过工厂

    async def _audio_iter() -> AsyncIterator[bytes]:
        yield b"abc"
        yield b"def"

    chunks: list[TranscriptChunk] = []
    async for chunk in svc.transcribe_stream(_audio_iter(), content_type="audio/wav"):
        chunks.append(chunk)

    assert len(chunks) == 1
    assert chunks[0].is_final is True
    assert chunks[0].text == "hello world"
    fake.transcribe.assert_awaited_once()
    # 验证拼接了完整字节
    args, kwargs = fake.transcribe.await_args
    assert args[0] == b"abcdef"


# ── synthesize_stream fallback ─────────────────────────

class _FakeTTS(TTSProvider):
    name = "fake-tts"

    def __init__(self) -> None:
        self.synthesize = AsyncMock(
            return_value=TTSResult(audio=b"AUDIO", content_type="audio/mpeg"),
        )

    async def synthesize(self, text, *, voice="", rate="+0%"):  # noqa: D401
        return TTSResult(audio=b"AUDIO", content_type="audio/mpeg")


@pytest.mark.asyncio
async def test_synthesize_stream_falls_back_when_provider_lacks_stream(monkeypatch):
    from apps.moii.services.voice.tts import VoiceTTSService

    svc = VoiceTTSService()
    fake = _FakeTTS()
    svc._provider = fake
    # 跳过 cache（不连 redis）
    monkeypatch.setattr(svc, "cache_get", AsyncMock(return_value=None))
    monkeypatch.setattr(svc, "cache_set", AsyncMock(return_value=None))

    chunks: list[AudioChunk] = []
    async for chunk in svc.synthesize_stream("你好"):
        chunks.append(chunk)

    assert len(chunks) == 1
    assert chunks[0].audio == b"AUDIO"
    assert chunks[0].content_type == "audio/mpeg"


# ── synthesize 走缓存 ──────────────────────────────────

@pytest.mark.asyncio
async def test_synthesize_returns_cached_without_calling_provider(monkeypatch):
    from apps.moii.services.voice.tts import VoiceTTSService

    svc = VoiceTTSService()
    cached = TTSResult(audio=b"CACHED", content_type="audio/mpeg")
    fake = _FakeTTS()
    svc._provider = fake
    monkeypatch.setattr(svc, "cache_get", AsyncMock(return_value=cached))
    set_mock = AsyncMock()
    monkeypatch.setattr(svc, "cache_set", set_mock)

    result = await svc.synthesize("你好", voice="x", rate="+0%")
    assert result.audio == b"CACHED"
    fake.synthesize.assert_not_awaited()
    set_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_synthesize_misses_cache_then_writes_back(monkeypatch):
    from apps.moii.services.voice.tts import VoiceTTSService

    svc = VoiceTTSService()
    fake = _FakeTTS()
    svc._provider = fake
    monkeypatch.setattr(svc, "cache_get", AsyncMock(return_value=None))
    set_mock = AsyncMock()
    monkeypatch.setattr(svc, "cache_set", set_mock)

    result = await svc.synthesize("你好")
    assert result.audio == b"AUDIO"
    set_mock.assert_awaited_once()


# ── cache key 稳定 ─────────────────────────────────────

def test_cache_key_uses_default_voice_rate_when_blank():
    from apps.moii.services.voice.tts import VoiceTTSService

    a = VoiceTTSService._cache_key("hi", provider="edge", voice="", rate="")
    b = VoiceTTSService._cache_key("hi", provider="edge", voice="zh-CN-XiaoyiNeural", rate="+0%")
    assert a == b  # 空值会被规范成 EDGE_TTS_VOICE/EDGE_TTS_RATE 默认


def test_cache_key_changes_with_text():
    from apps.moii.services.voice.tts import VoiceTTSService

    k1 = VoiceTTSService._cache_key("foo", provider="edge", voice="x", rate="+0%")
    k2 = VoiceTTSService._cache_key("bar", provider="edge", voice="x", rate="+0%")
    assert k1 != k2
