"""FunASR STT provider — 阿里 Paraformer 开源方案，本地跑，零凭证。

为什么引入：
- 生产语音链路（LiveKit Agent）需要服务端 STT 连续转写音频流
- 阿里云 NLS 凭证阻塞（Q5 待运维，deadline 未知），不能等
- FunASR 是阿里官方开源，Paraformer 非自回归架构真流式，中文效果
  在开源圈第一档；CPU 可跑 int8 量化，单机并发 2-3 足够网吧场景
- 桌宠端也用 FunASR（端侧），服务端这条是为 LiveKit 路径补
  （HTTP 点按路径走桌宠端侧 FunASR，不经过这里）

配置:
    STT_PROVIDER=funasr
    FUNASR_MODEL=paraformer-zh-streaming   # 默认真流式版；一次性可换 paraformer-zh
    FUNASR_MODEL_REVISION=v2.0.4           # modelscope hub 版本锁
    FUNASR_VAD_MODEL=fsmn-vad              # 流式 VAD（piece-wise 切句）
    FUNASR_DEVICE=cpu                      # cpu / cuda:0
    FUNASR_NGPU=0                          # 传 funasr 的 ngpu 参数
    FUNASR_DISABLE_UPDATE=true             # 关掉 modelscope 自动 check 更新（启动快 5s+）

模型选型（review fix #78）:
    默认 `paraformer-zh-streaming` = 非自回归 chunk-based，支持 transcribe_stream
    真流式 partial/final；一次性 transcribe() 也能用（同 model）。
    非流式 `paraformer-zh` 一次性识别质量略高但不支持 chunk_size 流式 generate。
    若只用 HTTP /v1/audio/transcribe 不走 LiveKit，可 export 切 paraformer-zh。

安装:
    pip install funasr>=1.1.0 modelscope>=1.17.0
模型首次加载自动从 modelscope hub 拉（~420MB），走 HF_ENDPOINT/MODELSCOPE_DOMAIN 镜像

硬规则（voice_proxy_design.md §10 #4）：
    流式 STT 必须 partial/final 三态 —— 本 provider transcribe_stream() 满足
"""

from __future__ import annotations

import asyncio
import logging
import os
import struct
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

from core.config import AUDIO_REQUEST_TIMEOUT
from providers.base import STTProvider, TranscriptChunk

logger = logging.getLogger(__name__)


# ── env 读取（避免污染 core/config.py 直到稳定） ─────────

FUNASR_MODEL = os.getenv("FUNASR_MODEL", "paraformer-zh-streaming")
FUNASR_MODEL_REVISION = os.getenv("FUNASR_MODEL_REVISION", "v2.0.4")
FUNASR_VAD_MODEL = os.getenv("FUNASR_VAD_MODEL", "fsmn-vad")
FUNASR_DEVICE = os.getenv("FUNASR_DEVICE", "cpu")
FUNASR_NGPU = int(os.getenv("FUNASR_NGPU", "0"))
FUNASR_DISABLE_UPDATE = os.getenv("FUNASR_DISABLE_UPDATE", "true").lower() == "true"

# 流式片段窗口：FunASR Paraformer 流式推荐 chunk_size=[0, 10, 5]
# 代表 encoder lookback=0 / chunk=10*60ms=600ms / lookahead=5*60ms=300ms
FUNASR_STREAM_CHUNK = [0, 10, 5]


_model = None
_model_lock = asyncio.Lock()


async def _get_model():
    global _model
    if _model is None:
        async with _model_lock:
            if _model is None:
                if FUNASR_DISABLE_UPDATE:
                    os.environ.setdefault("FUNASR_DISABLE_UPDATE", "True")
                logger.info(
                    "加载 FunASR 模型 model=%s vad=%s device=%s ngpu=%d…",
                    FUNASR_MODEL, FUNASR_VAD_MODEL, FUNASR_DEVICE, FUNASR_NGPU,
                )
                from funasr import AutoModel  # type: ignore

                _model = await asyncio.to_thread(
                    AutoModel,
                    model=FUNASR_MODEL,
                    model_revision=FUNASR_MODEL_REVISION,
                    vad_model=FUNASR_VAD_MODEL,
                    device=FUNASR_DEVICE,
                    ngpu=FUNASR_NGPU,
                    disable_update=FUNASR_DISABLE_UPDATE,
                )
                logger.info("FunASR 模型加载完成")
    return _model


def _parse_pcm_params(content_type: str) -> tuple[int, int, int] | None:
    """识别 raw PCM；沿用 stt_whisper.py 的约定（默认 16kHz mono 16bit）"""
    ct = (content_type or "").lower()
    main = ct.split(";", 1)[0].strip()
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
    """给 raw PCM 前置 WAV 头 —— 与 stt_whisper 同款"""
    byte_rate = rate * channels * bits // 8
    block_align = channels * bits // 8
    data_len = len(pcm)
    header = b"".join([
        b"RIFF",
        struct.pack("<I", 36 + data_len),
        b"WAVE",
        b"fmt ",
        struct.pack("<I", 16),
        struct.pack("<H", 1),
        struct.pack("<H", channels),
        struct.pack("<I", rate),
        struct.pack("<I", byte_rate),
        struct.pack("<H", block_align),
        struct.pack("<H", bits),
        b"data",
        struct.pack("<I", data_len),
    ])
    return header + pcm


def _generate_sync(path_or_pcm, *, language: str, is_pcm: bool = False) -> str:
    """一次性识别：model.generate 返回 list[{"key":..,"text":".."}]

    path: 文件路径（wav/mp3/ogg/...）
    pcm: np.ndarray or torch tensor，16kHz mono float32
    """
    assert _model is not None
    kwargs = {"input": path_or_pcm, "cache": {}}
    # Paraformer 支持通过 hotword 引导（这里不用，留给后续运营配置）
    result = _model.generate(**kwargs)
    if not result:
        return ""
    return "".join(r.get("text", "") for r in result).strip()


class FunASRSTT(STTProvider):
    name = "funasr"

    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/wav",
        language: str = "zh-CN",
    ) -> str:
        await _get_model()  # 确保加载

        # raw PCM 包 WAV 头再落盘（同 whisper 路径）；容器格式直写
        pcm = _parse_pcm_params(content_type)
        if pcm is not None:
            rate, channels, bits = pcm
            audio = _wrap_pcm_as_wav(audio, rate, channels, bits)
            ext = ".wav"
        else:
            ct = (content_type or "").lower()
            if "mp3" in ct or "mpeg" in ct:
                ext = ".mp3"
            elif "ogg" in ct:
                ext = ".ogg"
            elif "flac" in ct:
                ext = ".flac"
            elif "webm" in ct:
                ext = ".webm"
            elif "m4a" in ct or "mp4" in ct:
                ext = ".m4a"
            else:
                ext = ".wav"

        fd, tmp_path = tempfile.mkstemp(suffix=ext, prefix="stt_funasr_")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(audio)
            try:
                text = await asyncio.wait_for(
                    asyncio.to_thread(_generate_sync, tmp_path, language=language),
                    timeout=AUDIO_REQUEST_TIMEOUT,
                )
            except asyncio.TimeoutError as e:
                raise TimeoutError(f"funasr 识别超时（>{AUDIO_REQUEST_TIMEOUT}s）") from e
            return text
        finally:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except Exception:
                pass

    async def transcribe_stream(
        self,
        audio_iter: AsyncIterator[bytes],
        *,
        content_type: str = "audio/wav",
        language: str = "zh-CN",
    ) -> AsyncIterator[TranscriptChunk]:
        """流式识别：partial/final 三态（硬规则 §10 #4）

        上游（LiveKit Agent）喂原始 PCM chunks（16kHz mono 16bit）
        FunASR Paraformer 真流式接口 model.generate(chunk_size=..., is_final=...)
        """
        await _get_model()
        assert _model is not None

        # 先检查 content_type —— 我们只支持 raw PCM 流式；容器流要先解码，
        # LiveKit Agent 喂的是 PCM 所以正常走；HTTP 上游通常不用 stream，
        # 走 transcribe 一次性路径
        pcm_params = _parse_pcm_params(content_type)
        if pcm_params is None:
            logger.warning(
                "funasr transcribe_stream 仅支持 raw PCM，当前 content_type=%s；"
                "降级到一次性聚合",
                content_type,
            )
            # 聚合 fallback
            chunks: list[bytes] = []
            async for c in audio_iter:
                chunks.append(c)
            text = await self.transcribe(
                b"".join(chunks), content_type=content_type, language=language,
            )
            yield TranscriptChunk(text=text, is_final=True)
            return

        rate, channels, bits = pcm_params
        if channels != 1 or bits != 16:
            logger.warning(
                "funasr 流式要求 mono 16bit，当前 channels=%d bits=%d；降级一次性",
                channels, bits,
            )
            chunks = []
            async for c in audio_iter:
                chunks.append(c)
            text = await self.transcribe(
                b"".join(chunks), content_type=content_type, language=language,
            )
            yield TranscriptChunk(text=text, is_final=True)
            return

        # Paraformer 真流式：维护 cache dict 跨 chunk 调用
        cache: dict = {}

        # 每 chunk ≈ 600ms 的 16kHz mono 16bit PCM = 19200 bytes（9600 samples）
        samples_per_chunk = FUNASR_STREAM_CHUNK[1] * 60 * rate // 1000
        bytes_per_chunk = samples_per_chunk * 2  # 16bit

        buffer = bytearray()
        accumulated = ""

        async for raw in audio_iter:
            buffer.extend(raw)
            while len(buffer) >= bytes_per_chunk:
                chunk = bytes(buffer[:bytes_per_chunk])
                del buffer[:bytes_per_chunk]
                text = await asyncio.to_thread(
                    _generate_stream_chunk, chunk, cache, False,
                )
                if text:
                    accumulated += text
                    yield TranscriptChunk(text=accumulated, is_final=False)

        # 末尾 buffer + is_final=True 结束流
        final_text = await asyncio.to_thread(
            _generate_stream_chunk, bytes(buffer), cache, True,
        )
        if final_text:
            accumulated += final_text
        yield TranscriptChunk(text=accumulated, is_final=True)


def _generate_stream_chunk(pcm_bytes: bytes, cache: dict, is_final: bool) -> str:
    """单 chunk 流式推理；在 to_thread 里调"""
    assert _model is not None
    if not pcm_bytes and not is_final:
        return ""
    import numpy as np

    # bytes → float32 numpy array（int16 / 32768.0）
    if pcm_bytes:
        pcm = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    else:
        pcm = np.zeros(0, dtype=np.float32)

    result = _model.generate(
        input=pcm,
        cache=cache,
        is_final=is_final,
        chunk_size=FUNASR_STREAM_CHUNK,
        encoder_chunk_look_back=4,
        decoder_chunk_look_back=1,
    )
    if not result:
        return ""
    return "".join(r.get("text", "") for r in result).strip()
