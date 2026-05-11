"""voice service 层 —— HTTP 端点和 LiveKit Agent 共用一套 STT/TTS 业务逻辑。

W4 H0 (#94)：先把 V4 地基铺好（service 层骨架 + 兼容 re-export），
W5 流式实装、W6 LiveKit Agent 复用本层，详见
``langgraph-server/docs/architecture/voice_proxy_design.md``。

硬规则（不可违反）：
1. LiveKit Agent 不得调 HTTP /v1/audio/*，必须直接 import 本模块
2. STT/TTS 逻辑只有一份在这里，传输层（main.py / LiveKit）只是壳子
"""

from __future__ import annotations

from .stt import VoiceSTTService, voice_stt_service
from .tts import VoiceTTSService, voice_tts_service

__all__ = [
    "VoiceSTTService",
    "voice_stt_service",
    "VoiceTTSService",
    "voice_tts_service",
]
