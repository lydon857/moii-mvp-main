"""W4 J1 (#95) — LiveKit Agent 窄接口适配桥测试

只测 lk_adapters.py 里独立于 LK SDK 的纯函数（transcribe_pcm / synthesize_text /
chat_once）。Agent 的 SDK 子类壳放在 livekit_agent.py，需 livekit-agents SDK
和真实 room 才能跑通，本期不在单测范围。

chat_once 走 dify_compat.handle_chat_blocking（langgraph 完整链路），为避免
unit-test 拉起整条 graph（cachetools / langfuse / postgres 依赖），用
sys.modules 注入 fake 模块。
"""

from __future__ import annotations

import sys
from types import ModuleType
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
def fake_dify_compat(monkeypatch):
    """注入 apps.moii.dify_compat fake，避免拉 langgraph 整条 graph"""
    fake = ModuleType("apps.moii.dify_compat")
    fake.handle_chat_blocking = AsyncMock(
        return_value={"answer": "OK", "conversation_id": "c", "metadata": {}},
    )
    monkeypatch.setitem(sys.modules, "apps.moii.dify_compat", fake)
    return fake


# ── transcribe_pcm ─────────────────────────────────────


@pytest.mark.asyncio
async def test_transcribe_pcm_calls_voice_stt_service():
    from apps.moii.services.voice import lk_adapters

    fake = AsyncMock(return_value="你好世界")
    with patch("apps.moii.services.voice.voice_stt_service.transcribe", new=fake):
        out = await lk_adapters.transcribe_pcm(b"PCMBYTES", language="zh-CN")

    assert out.text == "你好世界"
    assert out.language == "zh-CN"
    fake.assert_awaited_once()
    args, kwargs = fake.await_args
    assert args[0] == b"PCMBYTES"
    assert kwargs["content_type"] == "audio/pcm"


@pytest.mark.asyncio
async def test_transcribe_pcm_returns_empty_text_on_blank():
    from apps.moii.services.voice import lk_adapters

    with patch(
        "apps.moii.services.voice.voice_stt_service.transcribe",
        new=AsyncMock(return_value=""),
    ):
        out = await lk_adapters.transcribe_pcm(b"", language="zh-CN")
    assert out.text == ""


# ── synthesize_text ────────────────────────────────────


@pytest.mark.asyncio
async def test_synthesize_text_calls_voice_tts_service():
    from apps.moii.services.voice import lk_adapters
    from providers.base import TTSResult

    fake = AsyncMock(return_value=TTSResult(audio=b"MP3", content_type="audio/mpeg"))
    with patch("apps.moii.services.voice.voice_tts_service.synthesize", new=fake):
        out = await lk_adapters.synthesize_text("你好", voice="x", rate="+0%")

    assert out.audio == b"MP3"
    assert out.content_type == "audio/mpeg"
    fake.assert_awaited_once_with("你好", voice="x", rate="+0%")


# ── chat_once 走 langgraph ────────────────────────────


@pytest.mark.asyncio
async def test_chat_once_calls_handle_chat_blocking_with_inputs(fake_dify_compat):
    from apps.moii.services.voice import lk_adapters

    fake_dify_compat.handle_chat_blocking = AsyncMock(
        return_value={
            "answer": "好的",
            "conversation_id": "conv-abc",
            "metadata": {"intent": "faq"},
        }
    )

    out = await lk_adapters.chat_once(
        "现在几点",
        conversation_id="conv-abc",
        user="PC017",
        site_id="store-1",
        paper_id="CARD001",
        machine_no="PC017",
    )

    assert out.answer == "好的"
    assert out.conversation_id == "conv-abc"
    assert out.intent == "faq"
    fake_dify_compat.handle_chat_blocking.assert_awaited_once()
    kwargs = fake_dify_compat.handle_chat_blocking.await_args.kwargs
    assert kwargs["query"] == "现在几点"
    assert kwargs["conversation_id"] == "conv-abc"
    assert kwargs["user"] == "PC017"
    assert kwargs["inputs"]["site_id"] == "store-1"
    assert kwargs["inputs"]["paper_id"] == "CARD001"
    assert kwargs["inputs"]["machine_no"] == "PC017"
    assert kwargs["inputs"]["input_modality"] == "voice"


@pytest.mark.asyncio
async def test_chat_once_omits_blank_inputs(fake_dify_compat):
    from apps.moii.services.voice import lk_adapters

    fake_dify_compat.handle_chat_blocking = AsyncMock(
        return_value={"answer": "hi", "conversation_id": "c1", "metadata": {}}
    )

    out = await lk_adapters.chat_once("hi", conversation_id="c1", user="u1")

    inputs = fake_dify_compat.handle_chat_blocking.await_args.kwargs["inputs"]
    assert "site_id" not in inputs
    assert "paper_id" not in inputs
    assert "machine_no" not in inputs
    assert inputs["input_modality"] == "voice"
    assert out.intent == ""


@pytest.mark.asyncio
async def test_chat_once_falls_back_when_langgraph_throws(fake_dify_compat):
    from apps.moii.services.voice import lk_adapters

    fake_dify_compat.handle_chat_blocking = AsyncMock(
        side_effect=RuntimeError("langgraph crashed"),
    )

    out = await lk_adapters.chat_once("x", conversation_id="c1", user="u1")
    assert out.answer == "刚才没听清，请再说一遍。"
    assert out.conversation_id == "c1"


@pytest.mark.asyncio
async def test_chat_once_preserves_conv_id_on_blank_response(fake_dify_compat):
    from apps.moii.services.voice import lk_adapters

    fake_dify_compat.handle_chat_blocking = AsyncMock(return_value={})

    out = await lk_adapters.chat_once("x", conversation_id="c1", user="u1")
    assert out.answer == ""
    assert out.conversation_id == "c1"
