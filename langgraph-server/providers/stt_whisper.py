"""本地 Whisper STT provider — 基于 faster-whisper（CPU / int8）。

为什么加这个：W3 阿里云 NLS 凭证未到位，但需要本地/dev 环境能跑通
"说话 → 识别 → 回复 → TTS" 的完整语音闭环。faster-whisper 纯 CPU
base 模型 ~145MB、int8 量化、中文识别可用，首次加载后缓存模型到
/models 卷；后续 warm 调用 <2s。

生产环境（机器人 / 桌宠）仍走端侧 FunASR 或云端阿里云 NLS，不用这个。

配置:
    STT_PROVIDER=whisper
    WHISPER_MODEL=base          # tiny/base/small/medium
    WHISPER_DEVICE=cpu
    WHISPER_COMPUTE_TYPE=int8   # int8 / float16 / float32
    WHISPER_LANGUAGE=zh
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from pathlib import Path

from config import (
    AUDIO_REQUEST_TIMEOUT,
    WHISPER_COMPUTE_TYPE,
    WHISPER_DEVICE,
    WHISPER_LANGUAGE,
    WHISPER_MODEL,
)
from providers.base import STTProvider

logger = logging.getLogger(__name__)

_model = None
_model_lock = asyncio.Lock()


async def _get_model():
    global _model
    if _model is None:
        async with _model_lock:
            if _model is None:
                logger.info(
                    "加载 faster-whisper 模型 %s (device=%s, compute=%s)…",
                    WHISPER_MODEL, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE,
                )
                from faster_whisper import WhisperModel
                # download_root 走环境变量 HF_HOME / XDG_CACHE_HOME
                _model = await asyncio.to_thread(
                    WhisperModel,
                    WHISPER_MODEL,
                    device=WHISPER_DEVICE,
                    compute_type=WHISPER_COMPUTE_TYPE,
                )
                logger.info("faster-whisper 加载完成")
    return _model


def _ext_from_ct(content_type: str) -> str:
    ct = (content_type or "").lower()
    if "wav" in ct:
        return ".wav"
    if "mp3" in ct or "mpeg" in ct:
        return ".mp3"
    if "ogg" in ct:
        return ".ogg"
    if "flac" in ct:
        return ".flac"
    if "webm" in ct:
        return ".webm"
    if "m4a" in ct or "mp4" in ct:
        return ".m4a"
    return ".wav"


def _transcribe_sync(path: str, language: str) -> str:
    # 用已加载的全局模型；在 to_thread 里调用
    assert _model is not None
    segments, _info = _model.transcribe(
        path,
        language=language or None,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
        beam_size=1,   # 速度优先，网吧场景准确率已够
    )
    return "".join(seg.text for seg in segments).strip()


class WhisperSTT(STTProvider):
    name = "whisper"

    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/wav",
        language: str = "",
    ) -> str:
        await _get_model()  # 确保加载
        ext = _ext_from_ct(content_type)
        lang = language or WHISPER_LANGUAGE

        # faster-whisper 接受文件路径最稳（内部走 ffmpeg/ctranslate2）
        fd, tmp_path = tempfile.mkstemp(suffix=ext, prefix="stt_whisper_")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(audio)

            try:
                text = await asyncio.wait_for(
                    asyncio.to_thread(_transcribe_sync, tmp_path, lang),
                    timeout=AUDIO_REQUEST_TIMEOUT,
                )
            except asyncio.TimeoutError as e:
                raise TimeoutError(f"whisper 识别超时（>{AUDIO_REQUEST_TIMEOUT}s）") from e
            return text
        finally:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except Exception:
                pass
