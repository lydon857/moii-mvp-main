"""TTS service —— 包装 provider 工厂 + Redis 短句缓存。

短句缓存 Key: voice:tts:<provider>:<voice>:<rate>:sha1(text)[:16]
Value:       <content_type>\\n<audio_bytes>
仅 ≤ TTS_CACHE_MAX_TEXT 字才缓存；命中省一次 provider 调用。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator

from core.config import (
    EDGE_TTS_RATE,
    EDGE_TTS_VOICE,
    TTS_CACHE_MAX_TEXT,
    TTS_CACHE_TTL,
    TTS_PROVIDER,
)
from providers.base import AudioChunk, TTSProvider, TTSResult

logger = logging.getLogger(__name__)


def _build(name: str) -> TTSProvider:
    if name == "edge":
        from providers.tts_edge import EdgeTTS
        return EdgeTTS()
    if name == "aliyun":
        from providers.tts_aliyun import AliyunTTS
        return AliyunTTS()
    raise ValueError(f"未知 TTS provider: {name!r}（支持: edge, aliyun）")


class VoiceTTSService:
    def __init__(self) -> None:
        self._provider: TTSProvider | None = None
        self._lock = asyncio.Lock()
        self._bin_redis = None
        self._bin_lock = asyncio.Lock()

    async def get_provider(self) -> TTSProvider:
        if self._provider is None:
            async with self._lock:
                if self._provider is None:
                    self._provider = _build(TTS_PROVIDER)
                    logger.info("TTS provider 初始化: %s", self._provider.name)
        return self._provider

    # ── synthesize（含缓存） ─────────────────────────────────
    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "",
        rate: str = "",
    ) -> TTSResult:
        provider = await self.get_provider()
        cached = await self.cache_get(text, provider=provider.name, voice=voice, rate=rate)
        if cached is not None:
            return cached
        result = await provider.synthesize(text, voice=voice, rate=rate or "+0%")
        await self.cache_set(text, result, provider=provider.name, voice=voice, rate=rate)
        return result

    async def synthesize_stream(
        self,
        text: str,
        *,
        voice: str = "",
        rate: str = "",
    ) -> AsyncIterator[AudioChunk]:
        """流式 TTS。W5 后真实流式 provider 实装；当前一次性合成后单 chunk 返回。"""
        provider = await self.get_provider()
        try:
            async for chunk in provider.synthesize_stream(
                text, voice=voice, rate=rate or "+0%"
            ):
                yield chunk
            return
        except NotImplementedError:
            logger.info(
                "TTS provider %s 未实装 synthesize_stream，降级一次性",
                provider.name,
            )
        result = await self.synthesize(text, voice=voice, rate=rate)
        yield AudioChunk(audio=result.audio, content_type=result.content_type)

    # ── 短句缓存 ─────────────────────────────────────────────
    async def _get_bin_redis(self):
        if self._bin_redis is None:
            async with self._bin_lock:
                if self._bin_redis is None:
                    import redis.asyncio as aioredis
                    from core.config import REDIS_HOST, REDIS_INTENT_DB, REDIS_PASSWORD, REDIS_PORT
                    self._bin_redis = aioredis.Redis(
                        host=REDIS_HOST,
                        port=REDIS_PORT,
                        password=REDIS_PASSWORD or None,
                        db=REDIS_INTENT_DB,
                        decode_responses=False,
                        socket_connect_timeout=3,
                    )
        return self._bin_redis

    @staticmethod
    def _cache_key(text: str, *, provider: str, voice: str, rate: str) -> str:
        voice = voice or EDGE_TTS_VOICE
        rate = rate or EDGE_TTS_RATE
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]
        return f"voice:tts:{provider}:{voice}:{rate}:{digest}"

    async def cache_get(
        self, text: str, *, provider: str, voice: str = "", rate: str = ""
    ) -> TTSResult | None:
        if len(text) > TTS_CACHE_MAX_TEXT:
            return None
        try:
            r = await self._get_bin_redis()
            raw = await r.get(self._cache_key(text, provider=provider, voice=voice, rate=rate))
        except Exception:
            logger.warning("tts cache_get failed", exc_info=True)
            return None
        if not raw:
            return None
        sep = raw.find(b"\n")
        if sep < 0:
            return None
        ct = raw[:sep].decode("ascii", errors="replace")
        return TTSResult(audio=raw[sep + 1 :], content_type=ct)

    async def cache_set(
        self,
        text: str,
        result: TTSResult,
        *,
        provider: str,
        voice: str = "",
        rate: str = "",
    ) -> None:
        if len(text) > TTS_CACHE_MAX_TEXT or not result.audio:
            return
        try:
            r = await self._get_bin_redis()
            payload = result.content_type.encode("ascii") + b"\n" + result.audio
            await r.set(
                self._cache_key(text, provider=provider, voice=voice, rate=rate),
                payload,
                ex=TTS_CACHE_TTL,
            )
        except Exception:
            logger.warning("tts cache_set failed", exc_info=True)


voice_tts_service = VoiceTTSService()
