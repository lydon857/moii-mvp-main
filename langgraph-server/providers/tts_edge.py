"""Edge-TTS provider — 微软匿名 TTS，零成本默认兜底。

Edge-TTS 走微软 public endpoint（无需 API Key），适合开发环境和低并发生产。
高并发/SLA 严格的场景应切到 aliyun。
"""

from __future__ import annotations

import asyncio
import logging

import edge_tts

from core.config import AUDIO_REQUEST_TIMEOUT, EDGE_TTS_RATE, EDGE_TTS_VOICE
from providers.base import TTSProvider, TTSResult

logger = logging.getLogger(__name__)


class EdgeTTS(TTSProvider):
    name = "edge"

    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "",
        rate: str = "",
    ) -> TTSResult:
        if not text.strip():
            raise ValueError("text 不能为空")
        voice = voice or EDGE_TTS_VOICE
        rate = rate or EDGE_TTS_RATE

        communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
        chunks: list[bytes] = []

        async def _collect() -> None:
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio":
                    chunks.append(chunk["data"])

        try:
            await asyncio.wait_for(_collect(), timeout=AUDIO_REQUEST_TIMEOUT)
        except asyncio.TimeoutError as e:
            raise TimeoutError(f"edge-tts 超时（>{AUDIO_REQUEST_TIMEOUT}s）") from e

        audio = b"".join(chunks)
        if not audio:
            raise RuntimeError("edge-tts 返回空音频流")

        logger.debug("edge-tts 合成成功: %d bytes, voice=%s", len(audio), voice)
        # Edge-TTS 固定输出 MP3 (audio-24khz-48kbitrate-mono-mp3)
        return TTSResult(audio=audio, content_type="audio/mpeg")
