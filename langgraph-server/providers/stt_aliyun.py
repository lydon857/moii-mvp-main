"""阿里云 NLS ASR provider — 占位实现，待凭证到位后补齐。

W3（2026-04-14）决策：先跳过 STT 云端实现，机器人/QT 继续用端侧 FunASR。
V4 接口保留、契约稳定（POST body=audio bytes → {"text": "..."}）。
"""

from __future__ import annotations

from core.config import ALIYUN_NLS_APPKEY, ALIYUN_NLS_TOKEN
from providers.base import STTProvider


class AliyunSTT(STTProvider):
    name = "aliyun"

    async def transcribe(
        self,
        audio: bytes,
        *,
        content_type: str = "audio/wav",
        language: str = "zh-CN",
    ) -> str:
        if not ALIYUN_NLS_APPKEY or not ALIYUN_NLS_TOKEN:
            raise NotImplementedError(
                "阿里云 NLS 凭证未配置（ALIYUN_NLS_APPKEY / ALIYUN_NLS_TOKEN），"
                "当前 W3 阶段先跳过云端 STT，机器人请走端侧 FunASR"
            )
        raise NotImplementedError("AliyunSTT 实现 TODO — 待凭证到位后补齐一句话识别 REST 调用")
