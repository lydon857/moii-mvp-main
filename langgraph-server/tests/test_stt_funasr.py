"""W5 S1 (#99) — FunASR STT provider 测试

不依赖 funasr / modelscope / numpy 真实安装；用 sys.modules 注入 fake，
测 provider 的工厂注册 + 流式分支 + 一次性降级路径。真模型跑只能在
装了 funasr 的环境 smoke 测，本期不算单测。
"""

from __future__ import annotations

import sys
import types
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.fixture
def fake_funasr(monkeypatch):
    """注入 funasr + numpy fake，让 stt_funasr 模块能 import"""
    fake_np = types.ModuleType("numpy")
    fake_np.frombuffer = MagicMock(return_value=MagicMock(astype=lambda _: MagicMock()))
    fake_np.zeros = MagicMock(return_value=MagicMock())
    fake_np.int16 = "int16"
    fake_np.float32 = "float32"
    monkeypatch.setitem(sys.modules, "numpy", fake_np)

    fake_funasr_mod = types.ModuleType("funasr")
    fake_model = MagicMock()
    fake_model.generate = MagicMock(return_value=[{"text": "你好世界"}])
    fake_funasr_mod.AutoModel = MagicMock(return_value=fake_model)
    monkeypatch.setitem(sys.modules, "funasr", fake_funasr_mod)

    # 清 _model 全局，保证测试间独立
    import providers.stt_funasr as mod
    mod._model = None
    return fake_model


# ── 工厂注册 ────────────────────────────────────────────


def test_voice_stt_service_factory_registers_funasr():
    from apps.moii.services.voice.stt import _build

    # 不需要真跑 —— 只要 _build("funasr") 不抛；类实例化走 lazy import
    provider = _build("funasr")
    assert provider.name == "funasr"


def test_voice_stt_service_unknown_raises():
    from apps.moii.services.voice.stt import _build

    with pytest.raises(ValueError, match="funasr, whisper"):
        _build("nonexistent")


# ── transcribe 一次性路径 ──────────────────────────────


@pytest.mark.asyncio
async def test_transcribe_pcm_wraps_wav_header(fake_funasr):
    from providers.stt_funasr import FunASRSTT

    stt = FunASRSTT()
    # raw PCM content-type → 内部加 WAV 头
    text = await stt.transcribe(
        b"\x00\x00" * 16000,   # 1s silence 16kHz mono
        content_type="audio/pcm; rate=16000; channels=1; bits=16",
    )
    assert text == "你好世界"
    fake_funasr.generate.assert_called_once()
    # input 是 tmp 文件路径
    call_kwargs = fake_funasr.generate.call_args.kwargs
    assert call_kwargs["input"].endswith(".wav")


@pytest.mark.asyncio
async def test_transcribe_container_format_uses_correct_ext(fake_funasr):
    from providers.stt_funasr import FunASRSTT

    stt = FunASRSTT()
    await stt.transcribe(b"fake-mp3-bytes", content_type="audio/mpeg")
    tmp_path = fake_funasr.generate.call_args.kwargs["input"]
    assert tmp_path.endswith(".mp3")


@pytest.mark.asyncio
async def test_transcribe_empty_generate_returns_empty(fake_funasr):
    from providers.stt_funasr import FunASRSTT

    fake_funasr.generate.return_value = []
    stt = FunASRSTT()
    text = await stt.transcribe(b"\x00\x00" * 100, content_type="audio/wav")
    assert text == ""


@pytest.mark.asyncio
async def test_transcribe_timeout_raises(fake_funasr, monkeypatch):
    from providers.stt_funasr import FunASRSTT

    # AUDIO_REQUEST_TIMEOUT 默认 15s；把它 patch 成 0.01s 来触发
    monkeypatch.setattr("providers.stt_funasr.AUDIO_REQUEST_TIMEOUT", 0.01)

    # to_thread 里跑一个真 sleep 来触发 timeout
    import asyncio as _asyncio

    async def _slow(*a, **kw):
        await _asyncio.sleep(1)
        return ""

    with patch("providers.stt_funasr._generate_sync", side_effect=lambda *a, **kw: __import__("time").sleep(1) or ""):
        stt = FunASRSTT()
        with pytest.raises(TimeoutError, match="funasr 识别超时"):
            await stt.transcribe(b"\x00" * 100, content_type="audio/wav")


# ── transcribe_stream 真流式路径 ───────────────────────


@pytest.mark.asyncio
async def test_transcribe_stream_non_pcm_falls_back_to_one_shot(fake_funasr):
    """非 PCM 容器流 → 聚合降级"""
    from providers.stt_funasr import FunASRSTT

    async def _iter():
        yield b"RIFF\x00\x00\x00\x00WAVE"
        yield b"more-data"

    stt = FunASRSTT()
    chunks = []
    async for chunk in stt.transcribe_stream(_iter(), content_type="audio/wav"):
        chunks.append(chunk)

    assert len(chunks) == 1
    assert chunks[0].is_final is True
    assert chunks[0].text == "你好世界"


@pytest.mark.asyncio
async def test_transcribe_stream_wrong_channels_falls_back(fake_funasr):
    """stereo / 24bit PCM → 聚合降级（FunASR 只吃 mono 16bit）"""
    from providers.stt_funasr import FunASRSTT

    async def _iter():
        yield b"\x00" * 100

    stt = FunASRSTT()
    chunks = []
    async for chunk in stt.transcribe_stream(
        _iter(), content_type="audio/pcm; rate=16000; channels=2; bits=16",
    ):
        chunks.append(chunk)

    assert len(chunks) == 1
    assert chunks[0].is_final


@pytest.mark.asyncio
async def test_transcribe_stream_pcm_yields_partial_then_final(fake_funasr, monkeypatch):
    """mono 16bit 16kHz PCM → 走真流式，出 N 个 partial + 1 个 final"""
    from providers.stt_funasr import FunASRSTT

    # 伪造 _generate_stream_chunk：前 2 chunk 返 "A"/"B"，最后 final 返 "end"
    call_idx = {"n": 0}

    def _stub(pcm_bytes, cache, is_final):
        call_idx["n"] += 1
        if is_final:
            return "!"
        return ["你好", "世界"][call_idx["n"] - 1] if call_idx["n"] <= 2 else ""

    monkeypatch.setattr("providers.stt_funasr._generate_stream_chunk", _stub)

    # 19200 bytes = 1 chunk；给 2 chunks 再尾部一小段
    async def _iter():
        yield b"\x00" * 19200
        yield b"\x00" * 19200
        yield b"\x00" * 100   # 剩余走 final

    stt = FunASRSTT()
    chunks = []
    async for c in stt.transcribe_stream(
        _iter(), content_type="audio/pcm; rate=16000; channels=1; bits=16",
    ):
        chunks.append(c)

    # 2 partial + 1 final
    assert len(chunks) == 3
    assert chunks[0].is_final is False
    assert chunks[0].text == "你好"
    assert chunks[1].is_final is False
    assert chunks[1].text == "你好世界"
    assert chunks[2].is_final is True
    assert chunks[2].text == "你好世界!"


# ── PCM 头解析工具 ─────────────────────────────────────


def test_parse_pcm_params_default():
    from providers.stt_funasr import _parse_pcm_params

    assert _parse_pcm_params("audio/pcm") == (16000, 1, 16)
    assert _parse_pcm_params("audio/l16") == (16000, 1, 16)


def test_parse_pcm_params_with_overrides():
    from providers.stt_funasr import _parse_pcm_params

    assert _parse_pcm_params("audio/pcm; rate=8000; channels=2") == (8000, 2, 16)


def test_parse_pcm_params_non_pcm_returns_none():
    from providers.stt_funasr import _parse_pcm_params

    assert _parse_pcm_params("audio/wav") is None
    assert _parse_pcm_params("audio/mpeg") is None


def test_wrap_pcm_as_wav_produces_valid_riff_header():
    from providers.stt_funasr import _wrap_pcm_as_wav

    pcm = b"\x00\x01" * 100
    wav = _wrap_pcm_as_wav(pcm, rate=16000, channels=1, bits=16)
    assert wav.startswith(b"RIFF")
    assert wav[8:12] == b"WAVE"
    assert wav[12:16] == b"fmt "
    # data chunk 内容一致
    assert wav.endswith(pcm)
