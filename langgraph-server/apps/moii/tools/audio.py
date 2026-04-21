"""语音 provider 工厂 + TTS Redis 文本缓存。

用法:
    stt = await get_stt()
    text = await stt.transcribe(audio_bytes, content_type="audio/wav")

    tts = await get_tts()
    result = await tts.synthesize("你好")
    # result.audio / result.content_type

缓存策略（见 config.TTS_CACHE_*）:
    key = voice:tts:<provider>:<voice>:<rate>:sha1(text)[:16]
    value = content_type||audio_bytes（字节串，redis binary value）
    仅对 ≤ TTS_CACHE_MAX_TEXT 字的文本缓存；命中直接回放省一次 provider 调用。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging

from core.config import (
    EDGE_TTS_RATE,
    EDGE_TTS_VOICE,
    STT_PROVIDER,
    TTS_CACHE_MAX_TEXT,
    TTS_CACHE_TTL,
    TTS_PROVIDER,
)
from providers.base import STTProvider, TTSProvider, TTSResult

logger = logging.getLogger(__name__)

_stt: STTProvider | None = None
_tts: TTSProvider | None = None
_stt_lock = asyncio.Lock()
_tts_lock = asyncio.Lock()


async def get_stt() -> STTProvider:
    global _stt
    if _stt is None:
        async with _stt_lock:
            if _stt is None:
                _stt = _build_stt(STT_PROVIDER)
                logger.info("STT provider 初始化: %s", _stt.name)
    return _stt


async def get_tts() -> TTSProvider:
    global _tts
    if _tts is None:
        async with _tts_lock:
            if _tts is None:
                _tts = _build_tts(TTS_PROVIDER)
                logger.info("TTS provider 初始化: %s", _tts.name)
    return _tts


def _build_stt(name: str) -> STTProvider:
    if name == "aliyun":
        from providers.stt_aliyun import AliyunSTT
        return AliyunSTT()
    if name == "tencent":
        from providers.stt_tencent import TencentSTT
        return TencentSTT()
    if name == "whisper":
        from providers.stt_whisper import WhisperSTT
        return WhisperSTT()
    raise ValueError(f"未知 STT provider: {name!r}（支持: aliyun, tencent, whisper）")


def _build_tts(name: str) -> TTSProvider:
    if name == "edge":
        from providers.tts_edge import EdgeTTS
        return EdgeTTS()
    if name == "aliyun":
        from providers.tts_aliyun import AliyunTTS
        return AliyunTTS()
    raise ValueError(f"未知 TTS provider: {name!r}（支持: edge, aliyun）")


# ── TTS 文本缓存 ─────────────────────────────────────────
# Redis 里用 bytes value；为了和现有 redis_client（decode_responses=True）
# 不打架，这里开独立连接（binary safe）

_bin_redis = None
_bin_lock = asyncio.Lock()


async def _get_bin_redis():
    global _bin_redis
    if _bin_redis is None:
        async with _bin_lock:
            if _bin_redis is None:
                import redis.asyncio as aioredis
                from core.config import REDIS_HOST, REDIS_INTENT_DB, REDIS_PASSWORD, REDIS_PORT
                _bin_redis = aioredis.Redis(
                    host=REDIS_HOST, port=REDIS_PORT,
                    password=REDIS_PASSWORD or None,
                    db=REDIS_INTENT_DB,
                    decode_responses=False,
                    socket_connect_timeout=3,
                )
    return _bin_redis


def _tts_cache_key(text: str, *, provider: str, voice: str, rate: str) -> str:
    voice = voice or EDGE_TTS_VOICE
    rate = rate or EDGE_TTS_RATE
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]
    return f"voice:tts:{provider}:{voice}:{rate}:{digest}"


async def tts_cache_get(
    text: str, *, provider: str, voice: str = "", rate: str = ""
) -> TTSResult | None:
    if len(text) > TTS_CACHE_MAX_TEXT:
        return None
    try:
        r = await _get_bin_redis()
        raw = await r.get(_tts_cache_key(text, provider=provider, voice=voice, rate=rate))
    except Exception:
        logger.warning("tts_cache_get failed", exc_info=True)
        return None
    if not raw:
        return None
    # value 结构: b"<content_type>\n<audio_bytes>"
    sep = raw.find(b"\n")
    if sep < 0:
        return None
    ct = raw[:sep].decode("ascii", errors="replace")
    audio = raw[sep + 1 :]
    return TTSResult(audio=audio, content_type=ct)


async def tts_cache_set(
    text: str, result: TTSResult, *, provider: str, voice: str = "", rate: str = ""
) -> None:
    if len(text) > TTS_CACHE_MAX_TEXT or not result.audio:
        return
    try:
        r = await _get_bin_redis()
        payload = result.content_type.encode("ascii") + b"\n" + result.audio
        await r.set(
            _tts_cache_key(text, provider=provider, voice=voice, rate=rate),
            payload,
            ex=TTS_CACHE_TTL,
        )
    except Exception:
        logger.warning("tts_cache_set failed", exc_info=True)
