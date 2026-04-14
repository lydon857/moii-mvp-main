"""语音 provider 抽象基类

分两路：
- STTProvider: 音频字节流 → 文本
- TTSProvider: 文本 → 音频字节流（+ content_type）

Provider 实现放在 providers/<name>.py，通过 tools/audio.py 工厂按名加载。
不在 __init__ 里做网络连接 —— 工厂是懒加载，首次使用才 import 对应实现。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class TTSResult:
    audio: bytes
    content_type: str  # e.g. "audio/mpeg", "audio/wav"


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
