"""阿里云 NLS TTS provider — 占位实现。

Edge-TTS 是默认 TTS。如要切到阿里云（更高稳定性/更多音色），补齐本文件并把
TTS_PROVIDER=aliyun。
"""

from __future__ import annotations

from core.config import ALIYUN_NLS_APPKEY, ALIYUN_NLS_TOKEN
from providers.base import TTSProvider, TTSResult


class AliyunTTS(TTSProvider):
    name = "aliyun"

    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "",
        rate: str = "+0%",
    ) -> TTSResult:
        if not ALIYUN_NLS_APPKEY or not ALIYUN_NLS_TOKEN:
            raise NotImplementedError(
                "阿里云 NLS 凭证未配置（ALIYUN_NLS_APPKEY / ALIYUN_NLS_TOKEN）"
            )
        raise NotImplementedError("AliyunTTS 实现 TODO — 待凭证到位后补齐")
