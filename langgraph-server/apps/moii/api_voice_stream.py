"""W4 — 桌宠语音 WS 流式通道（端侧 STT 文本上行 + 服务端流式 TTS 下行）

适用场景：桌宠端侧已有 STT 和唤醒词（何建峰 issue #42 范围内），不想拉
WebRTC/LiveKit 全套依赖；只要"持续连接 + 流式 TTS + 可打断"四件事。

设计与 LiveKit 路径并存（不替代）：
- LiveKit 路径（apps/moii/services/voice/livekit_agent.py）：服务端 STT，
  WebRTC 双向音频，未来情绪识别 / 多 participant / H5 演示走这条
- 本通道：1 对 1 WS，文本上行 / 二进制音频下行，桌宠批量场景的主通道

WS URL: /v1/voice/stream?token=<LANGGRAPH_API_TOKEN>
            &site_id=<>&machine_no=<>&paper_id=<可选>

⚠️ FastAPI 的 HTTP middleware 不会跑到 WebSocket 升级请求上，所以鉴权/速率
限制必须在端点函数里手工做。

上行（client → server，JSON 文本）：
    {"type":"user_text","text":"你好"}                    # 端侧 STT 出的文本
    {"type":"interrupt"}                                  # 端侧检测到用户开口 → 立刻停 TTS
    {"type":"ping"}                                       # 心跳，回 pong
    {"type":"close"}                                      # 主动断（也可直接关 WS）

下行（server → client）：
    text frame: {"type":"ready","conversation_id":"..."}
    text frame: {"type":"agent_state","new":"thinking|speaking|listening|interrupted"}
    text frame: {"type":"agent_text","text":"..."}        # 完整答复（先上屏文字气泡）
    binary frame: <音频 bytes>                            # TTS 流式音频块（mp3）
    text frame: {"type":"agent_audio_meta","content_type":"audio/mpeg"}  # 音频元数据
    text frame: {"type":"agent_done"}                     # 本轮 TTS 完
    text frame: {"type":"error","reason":"..."}
    text frame: {"type":"pong"}

打断语义：
    收到 interrupt 时：(a) cancel 当前 chat / TTS task；(b) 发 agent_state=interrupted；
    (c) 不再下发后续 chunk；(d) 收下一条 user_text 时回到 listening。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from contextlib import suppress

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from core.config import (
    EDGE_TTS_RATE,
    EDGE_TTS_VOICE,
    UPSTREAM_AUTH_USERNAME,
)

# 跟 apps/moii/main.py 里 API_AUTH_TOKEN 同源（默认 default bucket 用的 token）
# WS 升级握手不能带 Authorization header，鉴权走 query token；这里直接读 env
# 避免循环 import（main.py 已经 import 本模块的 router）。
LANGGRAPH_API_TOKEN = os.getenv("LANGGRAPH_API_TOKEN", "")

# 部署环境：生产模式必须配 token，不允许 fail-open 让 WS 完全无鉴权暴露。
_DEPLOY_ENV = os.getenv("DEPLOY_ENV", "DEVELOPMENT").upper()
_IS_PRODUCTION = _DEPLOY_ENV == "PRODUCTION"

logger = logging.getLogger(__name__)
router = APIRouter()


# 二进制音频块大小：太大客户端缓冲延迟高，太小 WS frame 开销大
_AUDIO_CHUNK_BYTES = 16 * 1024


# ── 限流：per-key 滑窗计数 ──────────────────────────────────
# WS 不走 HTTP middleware 的限流桶，单连接里无限发 user_text 会打爆 chat → EdgeTTS。
# 按 paper_id（优先）或 machine_no 做 key，60 秒窗口；超限发 error 帧不调 chat。
_VOICE_RATE_WINDOW_SEC = 60
_VOICE_RATE_LIMIT_PER_MIN = int(os.getenv("VOICE_WS_RATE_LIMIT_PER_MIN", "30"))
_voice_rate_buckets: dict[str, list[float]] = {}
_VOICE_RATE_GC_INTERVAL = 300.0  # 每 5 分钟清不活跃 key
_voice_rate_last_gc: float = 0.0


def _check_voice_rate_limit(key: str) -> bool:
    """返回 True 表示通过，False 表示超限。

    单进程内存桶；多进程部署各自独立（够用，不需要 Redis）。
    """
    global _voice_rate_last_gc
    now = time.monotonic()
    cutoff = now - _VOICE_RATE_WINDOW_SEC

    # GC 不活跃 key
    if now - _voice_rate_last_gc > _VOICE_RATE_GC_INTERVAL:
        for k in list(_voice_rate_buckets.keys()):
            if not _voice_rate_buckets[k] or _voice_rate_buckets[k][-1] < cutoff:
                _voice_rate_buckets.pop(k, None)
        _voice_rate_last_gc = now

    bucket = _voice_rate_buckets.setdefault(key, [])
    bucket[:] = [t for t in bucket if t >= cutoff]
    if len(bucket) >= _VOICE_RATE_LIMIT_PER_MIN:
        return False
    bucket.append(now)
    return True


@router.websocket("/v1/voice/stream")
async def voice_stream(
    ws: WebSocket,
    token: str = Query("", description="LANGGRAPH_API_TOKEN，等同 HTTP Bearer"),
    site_id: str = Query(..., description="门店 ID（与部署 UPSTREAM_AUTH_USERNAME 一致）"),
    machine_no: str = Query(..., description="客户机 / 桌宠机号"),
    paper_id: str = Query("", description="用户 / 设备稳定 ID（用于记忆系统）"),
    voice: str = Query("", description="覆盖默认 TTS voice"),
    rate: str = Query("", description="覆盖默认 TTS 语速 e.g. '+10%'"),
):
    # ── 鉴权（HTTP middleware 不覆盖 ws，自己来）──
    expected = (LANGGRAPH_API_TOKEN or "").strip()
    if not expected:
        # 生产环境漏配 LANGGRAPH_API_TOKEN 不能 fail-open 让 WS 完全无鉴权暴露
        if _IS_PRODUCTION:
            logger.error(
                "voice/stream rejected: LANGGRAPH_API_TOKEN 未设置但 DEPLOY_ENV=PRODUCTION，"
                "拒绝连接（fail-closed）"
            )
            await ws.close(code=status.WS_1008_POLICY_VIOLATION, reason="server_misconfigured")
            return
        # 非生产（dev / test）允许放行，方便本地调试
        logger.warning("voice/stream: LANGGRAPH_API_TOKEN 未设置，dev 模式放行")
    elif token.strip() != expected:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION, reason="unauthorized")
        return

    deploy_site_id = (UPSTREAM_AUTH_USERNAME or "").strip()
    if deploy_site_id and site_id.strip() != deploy_site_id:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION, reason="site_id mismatch")
        return

    await ws.accept()
    conv_id = f"ws-{site_id}-{machine_no}-{uuid.uuid4().hex[:8]}"
    user_key = paper_id or machine_no or f"ws-{uuid.uuid4().hex[:8]}"
    logger.info(
        "voice/stream connected site=%s machine=%s paper_id=%s conv=%s",
        site_id, machine_no, paper_id, conv_id,
    )

    # 当前轮的 chat+TTS task；新一轮或 interrupt 时取消旧的
    state: dict = {"task": None, "closed": False}

    async def _send_json(payload: dict) -> None:
        if state["closed"]:
            return
        try:
            await ws.send_text(json.dumps(payload, ensure_ascii=False))
        except Exception:
            logger.debug("send_json failed (ws closing)", exc_info=True)

    async def _send_state(new: str) -> None:
        await _send_json({"type": "agent_state", "new": new})

    await _send_json({"type": "ready", "conversation_id": conv_id})
    await _send_state("listening")

    async def _cancel_current() -> None:
        t = state["task"]
        if t and not t.done():
            t.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await t
        state["task"] = None

    async def _handle_user_text(text: str) -> None:
        # 直接复用 dify_compat（同 chat_once 走的就是它）+ providers.tts_edge，
        # 不依赖 apps.moii.services.voice 模块（那个分支独立于本分支）
        from apps.moii.dify_compat import handle_chat_blocking
        from providers.tts_edge import EdgeTTS

        # 限流：超出 per-key QPS cap 直接拒，不打 chat / TTS
        if not _check_voice_rate_limit(user_key):
            logger.warning(
                "voice/stream rate-limited key=%s window=%ds limit=%d",
                user_key, _VOICE_RATE_WINDOW_SEC, _VOICE_RATE_LIMIT_PER_MIN,
            )
            await _send_json({
                "type": "error",
                "reason": "rate_limit",
                "limit_per_min": _VOICE_RATE_LIMIT_PER_MIN,
            })
            await _send_state("listening")
            return

        await _send_state("thinking")

        chat_inputs: dict = {"input_modality": "voice"}
        if site_id:
            chat_inputs["site_id"] = site_id
        if paper_id:
            chat_inputs["paper_id"] = paper_id
        if machine_no:
            chat_inputs["machine_id"] = machine_no  # dify_compat state 字段名是 machine_id

        try:
            result = await handle_chat_blocking(
                query=text,
                conversation_id=conv_id,
                user=user_key,
                inputs=chat_inputs,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("chat 调用失败 conv=%s", conv_id)
            await _send_json({"type": "error", "reason": "chat_failed"})
            await _send_state("listening")
            return

        answer = (result.get("answer") or "").strip() if isinstance(result, dict) else ""
        if not answer:
            await _send_json({"type": "agent_text", "text": ""})
            await _send_json({"type": "agent_done"})
            await _send_state("listening")
            return

        await _send_json({"type": "agent_text", "text": answer})
        await _send_state("speaking")

        # TTS：edge 一次性合成 → 切块下发让客户端边收边播
        bytes_sent = 0
        try:
            tts = EdgeTTS()
            tts_result = await tts.synthesize(
                answer,
                voice=voice or EDGE_TTS_VOICE,
                rate=rate or EDGE_TTS_RATE or "+0%",
            )
            buf = tts_result.audio
            content_type = tts_result.content_type
            await _send_json({"type": "agent_audio_meta", "content_type": content_type})
            logger.info(
                "tts done ct=%s bytes=%d conv=%s",
                content_type, len(buf), conv_id,
            )
            for i in range(0, len(buf), _AUDIO_CHUNK_BYTES):
                if state["closed"]:
                    return
                piece = buf[i : i + _AUDIO_CHUNK_BYTES]
                try:
                    await ws.send_bytes(piece)
                    bytes_sent += len(piece)
                except Exception:
                    logger.exception("send_bytes failed conv=%s", conv_id)
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("TTS 失败 conv=%s", conv_id)
            await _send_json({"type": "error", "reason": "tts_failed"})

        logger.info("tts sent bytes=%d conv=%s", bytes_sent, conv_id)

        await _send_json({"type": "agent_done"})
        await _send_state("listening")

    try:
        while True:
            try:
                raw = await ws.receive_text()
            except WebSocketDisconnect:
                logger.info("voice/stream client disconnected conv=%s", conv_id)
                break

            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await _send_json({"type": "error", "reason": "invalid_json"})
                continue

            mtype = msg.get("type")
            if mtype == "user_text":
                text = (msg.get("text") or "").strip()
                if not text:
                    await _send_json({"type": "error", "reason": "empty_text"})
                    continue
                # 新一轮 → 中断旧 task
                await _cancel_current()
                state["task"] = asyncio.create_task(_handle_user_text(text))

            elif mtype == "interrupt":
                t0 = time.monotonic()
                await _cancel_current()
                await _send_state("interrupted")
                await _send_state("listening")
                logger.info(
                    "voice/stream interrupted conv=%s elapsed=%.1fms",
                    conv_id, (time.monotonic() - t0) * 1000,
                )

            elif mtype == "ping":
                await _send_json({"type": "pong"})

            elif mtype == "close":
                logger.info("voice/stream client requested close conv=%s", conv_id)
                break

            else:
                await _send_json({"type": "error", "reason": f"unknown_type:{mtype}"})
    finally:
        state["closed"] = True
        await _cancel_current()
        with suppress(Exception):
            await ws.close()
        logger.info("voice/stream closed conv=%s", conv_id)
