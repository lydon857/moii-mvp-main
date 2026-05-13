"""W4 J1 (#95) — LiveKit Agent 适配桥

隔离 livekit-agents SDK：本模块**对外只暴露窄接口纯函数**，
顶层不 import livekit.agents（让没装 SDK 的环境也能 unit-test 业务逻辑）。

硬规则 #1（voice_proxy_design.md §10）：
    LiveKit Agent 不得调 HTTP /v1/audio/* —— 必须直接函数调 voice service 层。
    本文件中所有适配器都只调 voice_stt_service / voice_tts_service /
    apps.moii.dify_compat.handle_chat_blocking，不出现任何 httpx / requests。

设计动机：
- livekit-agents 的 stt.STT / tts.TTS / llm.LLM 抽象基类在 0.x → 1.x 之间签名变化大，
  把对接窄接口抽成可独立测的纯函数，SDK 子类壳放在 livekit_agent.py
- chat_once 走 langgraph 完整链路（dispatcher → router → skill → aggregator → responder），
  让语音对话能享受 FAQ / billing / menu 等 skill，不只是裸 LLM
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


# ── 三个窄接口 ──────────────────────────────────────────


@dataclass(frozen=True)
class STTOutput:
    text: str
    language: str


async def transcribe_pcm(audio: bytes, *, language: str = "zh-CN") -> STTOutput:
    """Agent 收到一段 VAD 切句后的 PCM → 文本"""
    from apps.moii.services.voice import voice_stt_service

    text = await voice_stt_service.transcribe(
        audio, content_type="audio/pcm", language=language,
    )
    return STTOutput(text=text or "", language=language)


@dataclass(frozen=True)
class TTSOutput:
    audio: bytes
    content_type: str


async def synthesize_text(text: str, *, voice: str = "", rate: str = "") -> TTSOutput:
    """Agent 拿到 LLM 回复 → 合成音频"""
    from apps.moii.services.voice import voice_tts_service

    result = await voice_tts_service.synthesize(text, voice=voice, rate=rate)
    return TTSOutput(audio=result.audio, content_type=result.content_type)


@dataclass(frozen=True)
class ChatOutput:
    answer: str
    conversation_id: str
    intent: str


async def chat_once(
    user_text: str,
    *,
    conversation_id: str,
    user: str,
    site_id: str = "",
    paper_id: str = "",
    machine_no: str = "",
) -> ChatOutput:
    """Agent 一轮对话：走 langgraph 完整链路（dispatcher → router → skill → responder）

    与 HTTP /v1/chat-messages 同源 —— 复用 dify_compat.handle_chat_blocking
    （server-internal 函数调，不走 HTTP，符合硬规则 #1）。

    conversation_id 由 Agent 在 join Room 时生成一次，后续每轮带回，
    让 langgraph 有完整对话上下文。
    """
    from apps.moii.dify_compat import handle_chat_blocking

    inputs: dict = {}
    if site_id:
        inputs["site_id"] = site_id
    if paper_id:
        inputs["paper_id"] = paper_id
    if machine_no:
        inputs["machine_no"] = machine_no
    inputs.setdefault("input_modality", "voice")

    try:
        result = await handle_chat_blocking(
            query=user_text,
            conversation_id=conversation_id,
            user=user,
            inputs=inputs,
        )
    except Exception:
        logger.exception("Agent chat 调用失败 — 走兜底回复")
        return ChatOutput(
            answer="刚才没听清，请再说一遍。",
            conversation_id=conversation_id,
            intent="",
        )

    return ChatOutput(
        answer=result.get("answer", "") or "",
        conversation_id=result.get("conversation_id", conversation_id) or conversation_id,
        intent=(result.get("metadata") or {}).get("intent", "") or "",
    )
