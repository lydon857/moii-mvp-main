"""腾讯云 ASR provider — 占位实现（阿里云兜底方案）。"""

from __future__ import annotations

from core.config import TENCENT_ASR_APPID, TENCENT_ASR_SECRET_ID, TENCENT_ASR_SECRET_KEY
from providers.base import STTProvider


class TencentSTT(STTProvider):
    name = "tencent"

    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/wav",
        language: str = "zh-CN",
    ) -> str:
        if not (TENCENT_ASR_APPID and TENCENT_ASR_SECRET_ID and TENCENT_ASR_SECRET_KEY):
            raise NotImplementedError(
                "腾讯云 ASR 凭证未配置（TENCENT_ASR_APPID / SECRET_ID / SECRET_KEY）"
            )
        raise NotImplementedError("TencentSTT 实现 TODO — 待凭证到位后补齐")
