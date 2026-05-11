"""语音 provider 抽象基类

分两路：
- STTProvider: 音频字节流 → 文本
- TTSProvider: 文本 → 音频字节流（+ content_type）

Provider 实现放在 providers/<name>.py，通过 services/voice 工厂按名加载。
不在 __init__ 里做网络连接 —— 工厂是懒加载，首次使用才 import 对应实现。

W4 H0 (#94): 加 stream 抽象方法（默认 raise NotImplementedError，
W5+ 按 provider 逐个实装；voice service 在调用前查 hasattr / try-catch 降级）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass
class TTSResult:
    audio: bytes
    content_type: str  # e.g. "audio/mpeg", "audio/wav"


@dataclass
class TranscriptChunk:
    """流式 STT 输出片段"""
    text: str
    is_final: bool


@dataclass
class AudioChunk:
    """流式 TTS 输出片段"""
    audio: bytes
    content_type: str


class STTProvider(ABC):
    """音频转文本"""

    name: str = ""

    @abstractmethod
    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/wav",
        language: str = "zh-CN",
    ) -> str:
        ...

    async def transcribe_stream(
        self,
        audio_iter: AsyncIterator[bytes],
        *,
        content_type: str = "audio/wav",
        language: str = "zh-CN",
    ) -> AsyncIterator[TranscriptChunk]:
        """流式 STT；W5+ 实装。默认 NotImplementedError 由 service 层降级到 transcribe()"""
        raise NotImplementedError(f"{self.name} 暂未实现 transcribe_stream")
        yield  # noqa: pragma: no cover  让类型检查识别为 async generator


class TTSProvider(ABC):
    """文本转音频"""

    name: str = ""

    @abstractmethod
    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "",
        rate: str = "+0%",
    ) -> TTSResult:
        ...

    async def synthesize_stream(
        self,
        text: str,
        *,
        voice: str = "",
        rate: str = "+0%",
    ) -> AsyncIterator[AudioChunk]:
        """流式 TTS；W5+ 实装。默认 NotImplementedError 由 service 层降级到一次性 synthesize"""
        raise NotImplementedError(f"{self.name} 暂未实现 synthesize_stream")
        yield  # noqa: pragma: no cover
