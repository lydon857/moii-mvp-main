"""STT service —— 包装 provider 工厂，对上提供一次性 + 流式两套 API。

流式 API W5 才会实装真实 provider；本期先建骨架并提供一次性聚合的兜底实现，
保证传输层（HTTP / LiveKit）能直接按最终签名调用，不用等 W5。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from core.config import STT_PROVIDER
from providers.base import STTProvider, TranscriptChunk

logger = logging.getLogger(__name__)


def _build(name: str) -> STTProvider:
    if name == "funasr":
        from providers.stt_funasr import FunASRSTT
        return FunASRSTT()
    if name == "whisper":
        from providers.stt_whisper import WhisperSTT
        return WhisperSTT()
    if name == "aliyun":
        from providers.stt_aliyun import AliyunSTT
        return AliyunSTT()
    if name == "tencent":
        from providers.stt_tencent import TencentSTT
        return TencentSTT()
    raise ValueError(
        f"未知 STT provider: {name!r}（支持: funasr, whisper, aliyun, tencent）"
    )


class VoiceSTTService:
    """单例；首次使用按 STT_PROVIDER 懒加载 provider。"""

    def __init__(self) -> None:
        self._provider: STTProvider | None = None
        self._lock = asyncio.Lock()

    async def get_provider(self) -> STTProvider:
        if self._provider is None:
            async with self._lock:
                if self._provider is None:
                    self._provider = _build(STT_PROVIDER)
                    logger.info("STT provider 初始化: %s", self._provider.name)
        return self._provider

    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/wav",
        language: str = "zh-CN",
    ) -> str:
        provider = await self.get_provider()
        return await provider.transcribe(audio, content_type=content_type, language=language)

    async def transcribe_stream(
        self,
        audio_iter: AsyncIterator[bytes],
        *,
        content_type: str = "audio/wav",
        language: str = "zh-CN",
    ) -> AsyncIterator[TranscriptChunk]:
        """流式 STT。W5 后真实流式 provider 实装；当前先做一次性聚合 fallback。

        Fallback 行为：先 drain 完整 audio_iter，再调一次性 transcribe，
        最后 yield 一个 final TranscriptChunk。**这不是真正的流式**，
        延迟 = 整段说完 + transcribe 时延，仅供 LiveKit Agent 跑通链路用。
        """
        provider = await self.get_provider()
        try:
            async for chunk in provider.transcribe_stream(
                audio_iter, content_type=content_type, language=language
            ):
                yield chunk
            return
        except NotImplementedError:
            logger.info(
                "STT provider %s 未实装 transcribe_stream，降级一次性聚合",
                provider.name,
            )

        chunks: list[bytes] = []
        async for c in audio_iter:
            chunks.append(c)
        text = await provider.transcribe(
            b"".join(chunks), content_type=content_type, language=language
        )
        yield TranscriptChunk(text=text, is_final=True)


voice_stt_service = VoiceSTTService()
