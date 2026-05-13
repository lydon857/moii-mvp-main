"""W4 J1 (#95) — LiveKit Agent worker entrypoint

只在容器（livekit-agent profile）里运行；本模块**顶层不 import livekit.agents**，
所有 SDK 引用都在 entrypoint() 里 lazy import，让 unit-test 能 import 本模块。

核心循环（伪代码）：
    1. ctx.connect() —— Worker 收到 dispatch 加入 room
    2. 等第一个 participant；从 metadata 解析 site_id/machine_no
    3. 构造 VoiceAssistant：
         - VAD: silero（livekit-plugins-silero）
         - STT/TTS/LLM: lk_adapters 三个窄接口的 SDK 子类壳
         - allow_interruptions=True  ← 硬规则 #5（barge-in）
    4. 把 VoiceAssistant 事件原样推到 DataChannel（让客户端亮灯）
    5. assistant.start(room, participant)
    6. 等 participant 离开 → 自然结束（不做 idle 主动断开，持续对话靠 SDK 自己跑）

被 cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint)) 调起。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from typing import Any

from core.config import (
    EDGE_TTS_RATE,
    EDGE_TTS_VOICE,
    PERSONA_NAME,
)

logger = logging.getLogger(__name__)


DEFAULT_SYSTEM_PROMPT = (
    f"你是网咖里的语音助手「{PERSONA_NAME}」，简短、口语化地回答顾客问题。"
    f"如果遇到电脑故障类问题，告诉顾客'稍等，让{PERSONA_NAME}帮你查一下'，并保持简短。"
    "不要超过两句话。"
)


_UUID8_RE = re.compile(r"[0-9a-f]{8}$")


def _parse_participant_meta(participant: Any) -> dict[str, str]:
    """从 LiveKit Participant.metadata 解析 site_id/machine_no/paper_id

    优先读 metadata（H0 token 端点在 JWT 里塞 JSON metadata）；
    identity 只做兜底：形如 `<site>-<machine>-<uuid8>`，因为 site_id 可能
    含 `-`（review fix #73：原 `split("-")[0/1]` 解析 `store-1-PC017-abc12345`
    会误成 `site=store, machine=1`）。改成从右往左：
        1. rstrip 最后一个 `-<8 hex>` 是 uuid 后缀（可选）
        2. 剩下按最后一个 `-` 劈开 → site 在前、machine 在后
    machine_no 含 `-` 的场景不支持（网吧实际机号通常纯字母+数字）。
    """
    out: dict[str, str] = {"site_id": "", "machine_no": "", "paper_id": ""}
    raw = (getattr(participant, "metadata", "") or "").strip()
    if raw:
        try:
            data = json.loads(raw)
            for k in out:
                v = data.get(k, "")
                if isinstance(v, str):
                    out[k] = v
        except Exception:
            logger.debug("participant metadata 非 JSON，回落 identity 解析", exc_info=True)

    # metadata 已完整 → 跳过 fallback
    if out["site_id"] and out["machine_no"]:
        return out

    identity = getattr(participant, "identity", "") or ""
    if not identity:
        return out

    # 剥 uuid 后缀（如果有）
    body = identity
    m = _UUID8_RE.search(identity)
    if m and m.start() > 0 and identity[m.start() - 1] == "-":
        body = identity[: m.start() - 1]

    # 按最后一个 `-` 劈 → site_id 在前、machine_no 在后
    if "-" in body:
        site_part, machine_part = body.rsplit("-", 1)
        out["site_id"] = out["site_id"] or site_part
        out["machine_no"] = out["machine_no"] or machine_part
    else:
        # 无分隔符 → 当 site_id 用（保守）
        out["site_id"] = out["site_id"] or body
    return out


async def entrypoint(ctx: Any) -> None:  # ctx: livekit.agents.JobContext
    from livekit.agents import (  # type: ignore
        AutoSubscribe,
        JobContext,
        llm as lk_llm,
        stt as lk_stt,
        tts as lk_tts,
        voice_assistant,
    )
    from livekit.plugins import silero  # type: ignore

    from apps.moii.services.voice.lk_adapters import (
        chat_once,
        synthesize_text,
        transcribe_pcm,
    )

    job_ctx: JobContext = ctx
    await job_ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
    logger.info("agent connected to room=%s", job_ctx.room.name)

    participant = await job_ctx.wait_for_participant()
    meta = _parse_participant_meta(participant)
    logger.info(
        "first participant joined: identity=%s site=%s machine=%s",
        participant.identity, meta["site_id"], meta["machine_no"],
    )

    # langgraph 对话上下文：一个 Agent 实例 = 一个 conversation
    conv_id = f"lk-{job_ctx.room.name}-{uuid.uuid4().hex[:8]}"
    user_key = meta["machine_no"] or participant.identity

    # ── SDK 子类壳（依赖 livekit.agents 已装）──────────────

    # ⚠️ SDK 版本强耦合：下列子类覆写的是 livekit-agents 0.11.x 的内部抽象方法：
    #   - lk_stt.STT._recognize_impl(buffer, *, language, conn_options)
    #   - lk_tts.TTS.synthesize(text, *, conn_options) → ChunkedStream
    #   - lk_llm.LLM.chat(*, chat_ctx, conn_options, fnc_ctx, temperature, n, parallel_tool_calls)
    # 这些签名在 livekit-agents 1.x 有 breaking（方法名/参数变更），type: ignore[override] 会
    # 在升级到不兼容版本时**静默失效**：Python 不会报错，运行时才暴露。
    # 锁定措施：requirements.txt 已写 `livekit-agents>=0.11.0,<2.0`；若将来解上界，
    # 必须同步做：(a) 更新本文件的子类签名；(b) 跑 livekit-agents 官方 example bot 确认能 join room。
    class _STT(lk_stt.STT):
        def __init__(self) -> None:
            super().__init__(
                capabilities=lk_stt.STTCapabilities(streaming=False, interim_results=False),
            )

        async def _recognize_impl(self, buffer, *, language: str | None = None, conn_options=None):  # type: ignore[override]
            from livekit.agents import utils as lk_utils

            audio = bytes(lk_utils.merge_frames(buffer).data)
            out = await transcribe_pcm(audio, language=language or "zh-CN")
            return lk_stt.SpeechEvent(
                type=lk_stt.SpeechEventType.FINAL_TRANSCRIPT,
                alternatives=[
                    lk_stt.SpeechData(language=language or "zh-CN", text=out.text),
                ],
            )

    class _TTS(lk_tts.TTS):
        def __init__(self) -> None:
            super().__init__(
                capabilities=lk_tts.TTSCapabilities(streaming=False),
                sample_rate=24000,
                num_channels=1,
            )

        def synthesize(self, text: str, *, conn_options=None):  # type: ignore[override]
            from livekit import rtc as lk_rtc
            import subprocess

            def _mp3_to_pcm(mp3_bytes: bytes, sample_rate: int = 24000) -> bytes:
                """ffmpeg 解 MP3 → s16le mono PCM；镜像里 ffmpeg 已装（faster-whisper 用）。"""
                proc = subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error",
                     "-i", "pipe:0",
                     "-f", "s16le", "-ac", "1", "-ar", str(sample_rate),
                     "pipe:1"],
                    input=mp3_bytes,
                    capture_output=True,
                    check=True,
                )
                return proc.stdout

            class _Stream(lk_tts.ChunkedStream):
                def __init__(_self, parent: lk_tts.TTS, text: str) -> None:
                    super().__init__(tts=parent, text=text)
                    _self._text = text

                async def _main_task(_self) -> None:
                    out = await synthesize_text(
                        _self._text, voice=EDGE_TTS_VOICE, rate=EDGE_TTS_RATE,
                    )
                    sr = 24000
                    nc = 1
                    if out.content_type == "audio/mpeg":
                        # MP3 → PCM s16le 24kHz mono via ffmpeg
                        pcm = _mp3_to_pcm(out.audio, sample_rate=sr)
                    else:
                        pcm = out.audio
                    samples = len(pcm) // (2 * nc)  # 16-bit signed = 2 bytes/sample
                    frame = lk_rtc.AudioFrame(
                        data=pcm, sample_rate=sr, num_channels=nc,
                        samples_per_channel=samples,
                    )
                    _self._event_ch.send_nowait(
                        lk_tts.SynthesizedAudio(
                            frame=frame, request_id=uuid.uuid4().hex[:16],
                        )
                    )

            return _Stream(self, text)

    class _LLM(lk_llm.LLM):
        def chat(self, *, chat_ctx, conn_options=None, fnc_ctx=None, temperature=None, n=None, parallel_tool_calls=None):  # type: ignore[override]
            class _Stream(lk_llm.LLMStream):
                def __init__(_self, parent: lk_llm.LLM, chat_ctx) -> None:
                    super().__init__(llm=parent, chat_ctx=chat_ctx, fnc_ctx=None)

                async def _main_task(_self) -> None:
                    user_text = _last_user_text(chat_ctx)
                    out = await chat_once(
                        user_text,
                        conversation_id=conv_id,
                        user=user_key,
                        site_id=meta["site_id"],
                        paper_id=meta["paper_id"],
                        machine_no=meta["machine_no"],
                    )
                    _self._event_ch.send_nowait(
                        lk_llm.ChatChunk(
                            request_id=conv_id,
                            choices=[
                                lk_llm.Choice(
                                    delta=lk_llm.ChoiceDelta(role="assistant", content=out.answer),
                                    index=0,
                                ),
                            ],
                        )
                    )

            return _Stream(self, chat_ctx)

    # silero VAD：
    # - activation_threshold=0.35（默认 0.5）兼顾蓝牙 HFP / 远场麦弱信号场景
    # - min_speech_duration=0.2s 滤掉碎片噪声（rc13 用 0.05s 把一句话切成 5 段，
    #   每段单独走 Whisper 触发 initial_prompt 幻觉）
    # - min_silence_duration=0.7s 让一句话不会被中间换气切断；网吧顾客语速一般
    assistant = voice_assistant.VoiceAssistant(
        vad=silero.VAD.load(
            activation_threshold=0.35,
            min_speech_duration=0.2,
            min_silence_duration=0.7,
        ),
        stt=_STT(),
        llm=_LLM(),
        tts=_TTS(),
        allow_interruptions=True,
        chat_ctx=lk_llm.ChatContext().append(role="system", text=DEFAULT_SYSTEM_PROMPT),
    )

    # ── DataChannel 状态镜像 ─────────────────────────────
    # 不再用自定义状态机做 transition 合法性检查 —— 0.11.x VoicePipelineAgent
    # 的事件序列跟 5 态状态机的预设不一致（比如 listening→speaking 直接跳），
    # 强行卡 transition 会丢事件、灯不亮。直接把事件原样推给客户端即可，
    # 桌宠 UI 自己判断怎么显示。
    def _publish_state(new_state: str) -> None:
        async def _send() -> None:
            try:
                await job_ctx.room.local_participant.publish_data(
                    json.dumps({"type": "agent_state", "new": new_state}).encode(),
                    reliable=True,
                )
            except Exception:
                logger.debug("publish state failed (room closing)", exc_info=True)
        asyncio.create_task(_send())

    @assistant.on("user_started_speaking")
    def _on_user_start(*_a: Any) -> None:
        _publish_state("listening")

    @assistant.on("user_speech_committed")
    def _on_user_committed(*_a: Any) -> None:
        _publish_state("thinking")

    @assistant.on("agent_started_speaking")
    def _on_agent_start(*_a: Any) -> None:
        _publish_state("speaking")

    @assistant.on("agent_stopped_speaking")
    def _on_agent_stop(*_a: Any) -> None:
        _publish_state("listening")

    @assistant.on("agent_speech_interrupted")
    def _on_agent_interrupted(*_a: Any) -> None:
        _publish_state("interrupted")

    assistant.start(job_ctx.room, participant)
    _publish_state("listening")

    # Agent 跟 room/participant 同生同死 —— 不再做 idle 超时主动断开。
    # participant 离开时 livekit-agents 框架会取消 job，这里 await 会抛
    # CancelledError；room close 也走同一路径。
    disconnected = asyncio.Event()

    @job_ctx.room.on("participant_disconnected")
    def _on_participant_left(p: Any) -> None:
        if p.identity == participant.identity:
            logger.info("participant %s left room=%s", p.identity, job_ctx.room.name)
            disconnected.set()

    try:
        await disconnected.wait()
    except asyncio.CancelledError:
        logger.info("agent job cancelled room=%s", job_ctx.room.name)
        raise


def _last_user_text(chat_ctx) -> str:
    for m in reversed(getattr(chat_ctx, "messages", [])):
        if getattr(m, "role", "") == "user":
            content = getattr(m, "content", "") or ""
            if isinstance(content, list):
                content = " ".join(str(c) for c in content if c)
            return str(content)
    return ""


def run() -> None:
    """Worker CLI 启动入口；docker-compose CMD 跑 ``python -m apps.moii.agents_runner``"""
    from livekit.agents import WorkerOptions, cli  # type: ignore

    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
