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
import struct
import tempfile
from pathlib import Path

from core.config import (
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


def _parse_pcm_params(content_type: str) -> tuple[int, int, int] | None:
    """识别 raw PCM 并解析采样率/声道数/位深。

    支持 `audio/pcm`、`audio/l16`、`audio/x-raw` 等；默认 16kHz / 单声道 / 16bit
    （voice_client_integration.md 约定的 QT 桌宠客户端格式）。可通过 content-type
    参数覆盖：`audio/pcm; rate=8000; channels=1; bits=16`。

    返回 None 表示不是 raw PCM，走原 `_ext_from_ct` 路径让 ffmpeg 解容器格式。
    """
    ct = (content_type or "").lower()
    main = ct.split(";", 1)[0].strip()
    # 已有容器格式（wav/mp3/ogg/...）不走 PCM 分支
    if main not in {"audio/pcm", "audio/l16", "audio/x-raw", "audio/x-pcm"}:
        return None
    rate, channels, bits = 16000, 1, 16
    for p in ct.split(";")[1:]:
        key, _, val = p.strip().partition("=")
        val = val.strip().strip('"')
        try:
            if key == "rate":
                rate = int(val)
            elif key == "channels":
                channels = int(val)
            elif key in {"bits", "bitsize", "bit"}:
                bits = int(val)
        except ValueError:
            continue
    return rate, channels, bits


def _wrap_pcm_as_wav(pcm: bytes, rate: int, channels: int, bits: int) -> bytes:
    """给 raw PCM 前置 RIFF/WAVE 头，让 ffmpeg 能正确解出 samples。"""
    byte_rate = rate * channels * bits // 8
    block_align = channels * bits // 8
    data_len = len(pcm)
    header = b"".join([
        b"RIFF",
        struct.pack("<I", 36 + data_len),
        b"WAVE",
        b"fmt ",
        struct.pack("<I", 16),        # PCM fmt chunk size
        struct.pack("<H", 1),         # audio format = PCM
        struct.pack("<H", channels),
        struct.pack("<I", rate),
        struct.pack("<I", byte_rate),
        struct.pack("<H", block_align),
        struct.pack("<H", bits),
        b"data",
        struct.pack("<I", data_len),
    ])
    return header + pcm


# Whisper 训练数据繁体偏多，纯 language=zh 默认输出繁体；
# 用 initial_prompt 给一段简体短语，引导后续 token 跟随简体（业界常用 trick）。
# 仅当用户没自定义 WHISPER_INITIAL_PROMPT 时启用。
_DEFAULT_ZH_PROMPT = "以下是普通话的句子。我想点餐，余额查询，机器编号。"


def _transcribe_sync(path: str, language: str) -> str:
    # 用已加载的全局模型；在 to_thread 里调用
    assert _model is not None
    initial_prompt = os.getenv("WHISPER_INITIAL_PROMPT", "").strip()
    if not initial_prompt and (language or "").startswith("zh"):
        initial_prompt = _DEFAULT_ZH_PROMPT

    kwargs = {
        "language": language or None,
        "vad_filter": True,
        "vad_parameters": {"min_silence_duration_ms": 400},
        "beam_size": 1,   # 速度优先，网吧场景准确率已够
    }
    if initial_prompt:
        kwargs["initial_prompt"] = initial_prompt

    segments, _info = _model.transcribe(path, **kwargs)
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
        lang = language or WHISPER_LANGUAGE
        # faster-whisper 只认 ISO 639-1 短码（zh / en / ja），不认 BCP-47 区域后缀（zh-CN / zh-TW / en-US）
        # LiveKit Agent 习惯传 "zh-CN"，这里规范化（取 "-" 之前部分 + 小写）
        if "-" in lang:
            lang = lang.split("-", 1)[0].lower()

        # raw PCM 要前置 WAV 头再落盘；否则 ffmpeg 把 headerless PCM 当坏 WAV 解
        pcm_params = _parse_pcm_params(content_type)
        if pcm_params is not None:
            rate, channels, bits = pcm_params
            audio = _wrap_pcm_as_wav(audio, rate, channels, bits)
            ext = ".wav"
            logger.debug(
                "raw PCM 包 WAV 头：rate=%d channels=%d bits=%d bytes=%d",
                rate, channels, bits, len(audio),
            )
        else:
            ext = _ext_from_ct(content_type)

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
