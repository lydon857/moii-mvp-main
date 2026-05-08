"""LiveKit 端到端 smoke：客户端模拟桌宠，验整条链路通。

链路（参照 docs/architecture/voice_proxy_design.md §9）：
    1. POST /v1/livekit/token  → 拿 url+token
    2. livekit.rtc.Room.connect(url, token)
    3. publish_track(LocalAudioTrack)  ← 推 wav 当作用户说话
    4. 收 DataChannel: {"type":"agent_state",...}  ← 5 态状态机镜像
    5. subscribe Agent 音轨  ← Agent 的 TTS 输出
    6. 退出条件（任一）:
         - 看到 listening → thinking → speaking 任一组合 + Agent 至少推过音频
         - 超时（默认 45s）

退出码:
    0 = 通过
    1 = 协议异常（连不上 / token 拒签 / Agent 没加 room）
    2 = 状态机/音频未出现（功能 bug）
    3 = 超时

依赖: livekit (livekit-rtc), livekit-api
    pip install livekit livekit-api
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import wave
from pathlib import Path

import httpx

logger = logging.getLogger("smoke-livekit")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")


# ── 1. 拿 token ────────────────────────────────────────────
async def fetch_token(endpoint: str, bearer: str, site_id: str, machine_no: str) -> dict:
    async with httpx.AsyncClient(timeout=10) as cli:
        resp = await cli.post(
            endpoint,
            headers={"Authorization": f"Bearer {bearer}", "Content-Type": "application/json"},
            json={"site_id": site_id, "machine_no": machine_no},
        )
    resp.raise_for_status()
    return resp.json()


# ── 2. 把 wav 帧泵进 LiveKit AudioSource ──────────────────
async def pump_wav_to_source(
    wav_path: Path,
    source,
    *,
    trailing_silence_sec: float = 1.5,
) -> None:
    """实时速率把 16kHz mono PCM16 的 wav 帧推进 source。

    wav 推完后追加 ``trailing_silence_sec`` 秒静音帧 —— silero VAD 需要看到
    "说话结束的一段静音"才会触发 ``user_speech_committed``，
    否则状态机停在 LISTENING 永远不进 THINKING。
    """
    from livekit import rtc

    # 每 20ms 一帧（与 silero VAD 推荐 chunk 一致）
    frames_per_chunk = 16000 // 50  # 320 samples
    bytes_per_chunk = frames_per_chunk * 2
    silent_chunk = b"\x00" * bytes_per_chunk

    async def _emit(chunk: bytes) -> None:
        frame = rtc.AudioFrame(
            data=chunk,
            sample_rate=16000,
            num_channels=1,
            samples_per_channel=frames_per_chunk,
        )
        await source.capture_frame(frame)
        await asyncio.sleep(frames_per_chunk / 16000)  # 实时节奏

    with wave.open(str(wav_path)) as w:
        assert w.getframerate() == 16000, "smoke wav 必须是 16kHz"
        assert w.getnchannels() == 1, "smoke wav 必须是 mono"
        assert w.getsampwidth() == 2, "smoke wav 必须是 16-bit PCM"

        while True:
            chunk = w.readframes(frames_per_chunk)
            if not chunk:
                break
            if len(chunk) < bytes_per_chunk:
                chunk += b"\x00" * (bytes_per_chunk - len(chunk))
            await _emit(chunk)

    logger.info(
        "用户音频推完（%.2fs），追加 %.1fs 尾部静音让 silero VAD 触发 utterance-end",
        wav_path.stat().st_size / 32000, trailing_silence_sec,
    )

    silence_chunks = int(trailing_silence_sec * 50)  # 50 chunks/sec
    for _ in range(silence_chunks):
        await _emit(silent_chunk)


# ── 3. 主流程 ─────────────────────────────────────────────
async def main(args) -> int:
    from livekit import rtc

    logger.info("step 1: 拿 token")
    token_data = await fetch_token(args.token_endpoint, args.langgraph_token, args.site_id, args.machine_no)
    url, token, room_name = token_data["url"], token_data["token"], token_data["room"]
    logger.info("token OK; room=%s identity=%s", room_name, token_data["identity"])

    states_seen: set[str] = set()
    agent_audio_frames = 0
    transitions: list[tuple[str, str]] = []

    room = rtc.Room()

    @room.on("data_received")
    def _on_data(packet) -> None:
        nonlocal transitions
        try:
            msg = json.loads(packet.data.decode())
        except Exception:
            logger.debug("非 JSON DataChannel 包，忽略")
            return
        if msg.get("type") == "agent_state":
            old, new = msg.get("old"), msg.get("new")
            states_seen.add(new)
            transitions.append((old, new))
            logger.info("agent_state %s → %s", old, new)
        else:
            logger.info("DataChannel: %s", msg)

    @room.on("track_subscribed")
    def _on_track(track, pub, participant) -> None:
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            logger.info("订阅 Agent 音轨 from %s", participant.identity)
            asyncio.create_task(_count_agent_audio(track))

    async def _count_agent_audio(track) -> None:
        nonlocal agent_audio_frames
        stream = rtc.AudioStream(track)
        async for _frame in stream:
            agent_audio_frames += 1
            if agent_audio_frames % 50 == 0:
                logger.info("已收 Agent 音频 %d 帧", agent_audio_frames)

    @room.on("disconnected")
    def _on_disc(reason) -> None:
        logger.info("room disconnected: %s", reason)

    logger.info("step 2: 连 room %s", url)
    try:
        await room.connect(url, token, options=rtc.RoomOptions(auto_subscribe=True))
    except Exception as e:
        logger.error("room.connect 失败: %s", e)
        return 1

    logger.info("step 3: 等 Agent 加 room（livekit-agents dispatch 可能要几秒）")
    deadline_agent = asyncio.get_event_loop().time() + 15
    while asyncio.get_event_loop().time() < deadline_agent:
        peers = list(room.remote_participants.values())
        if peers:
            logger.info("Agent 已到：%s", [p.identity for p in peers])
            break
        await asyncio.sleep(0.5)
    else:
        logger.error("Agent 15s 未加 room — 检查 livekit-agent 容器是否在跑")
        await room.disconnect()
        return 1

    logger.info("step 4: 推用户音频")
    source = rtc.AudioSource(16000, 1)
    local_track = rtc.LocalAudioTrack.create_audio_track("mic", source)
    await room.local_participant.publish_track(local_track)

    pump_task = asyncio.create_task(pump_wav_to_source(Path(args.audio), source))

    logger.info("step 5: 等状态机完整链路 + Agent 音频，timeout=%ds", args.timeout_sec)
    required_states = {"listening", "thinking", "speaking"}
    deadline = asyncio.get_event_loop().time() + args.timeout_sec
    while asyncio.get_event_loop().time() < deadline:
        if required_states.issubset(states_seen) and agent_audio_frames > 0:
            logger.info("✓ 状态机 listening→thinking→speaking 全部命中 + Agent 已应答音频")
            break
        await asyncio.sleep(0.5)
    else:
        missing = sorted(required_states - states_seen)
        logger.error(
            "✗ %ds 内未观察到完整链路；missing_states=%s states_seen=%s agent_frames=%d transitions=%s",
            args.timeout_sec, missing, sorted(states_seen), agent_audio_frames, transitions,
        )
        pump_task.cancel()
        await room.disconnect()
        return 3

    pump_task.cancel()
    await room.disconnect()

    logger.info("=" * 60)
    logger.info("PASS")
    logger.info("  states_seen   : %s", sorted(states_seen))
    logger.info("  transitions   : %s", transitions)
    logger.info("  agent_frames  : %d", agent_audio_frames)
    return 0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--token-endpoint", required=True)
    p.add_argument("--langgraph-token", required=True)
    p.add_argument("--site-id", required=True)
    p.add_argument("--machine-no", required=True)
    p.add_argument("--audio", required=True, help="16kHz mono PCM16 wav 文件")
    p.add_argument("--timeout-sec", type=int, default=45)
    return p.parse_args()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args())))
