"""【兼容层】历史 import 路径，所有逻辑已迁到 ``apps.moii.services.voice``。

W4 H0 (#94) 起 voice service 层落地（HTTP / LiveKit Agent 共用一份）；
本文件只做 re-export，**不要在这里写新逻辑**。新代码请直接：

    from apps.moii.services.voice import voice_stt_service, voice_tts_service
"""

from __future__ import annotations

from apps.moii.services.voice import voice_stt_service, voice_tts_service
from providers.base import STTProvider, TTSProvider, TTSResult

__all__ = [
    "get_stt",
    "get_tts",
    "tts_cache_get",
    "tts_cache_set",
    "STTProvider",
    "TTSProvider",
    "TTSResult",
]


async def get_stt() -> STTProvider:
    return await voice_stt_service.get_provider()


async def get_tts() -> TTSProvider:
    return await voice_tts_service.get_provider()


async def tts_cache_get(
    text: str, *, provider: str, voice: str = "", rate: str = ""
) -> TTSResult | None:
    return await voice_tts_service.cache_get(text, provider=provider, voice=voice, rate=rate)


async def tts_cache_set(
    text: str,
    result: TTSResult,
    *,
    provider: str,
    voice: str = "",
    rate: str = "",
) -> None:
    await voice_tts_service.cache_set(
        text, result, provider=provider, voice=voice, rate=rate
    )
