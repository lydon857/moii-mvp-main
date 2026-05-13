"""W5 S3 (#101) — 分场景限流 classify_bucket 边界测试

voice_proxy_design.md §6 定稿的 4 维独立限流：
- stt      /v1/audio/transcribe               FunASR CPU 重
- tts      /v1/audio/synthesize               edge-tts + 缓存
- chat     /v1/chat-messages + /v1/room/*     langgraph
- livekit  /v1/livekit/token                  防刷 room
"""

from __future__ import annotations

import pytest

from apps.moii.api_routing import classify_bucket


_kw = dict(
    chat=30, admin=120, mcp=60,
    stt=20, tts=60, livekit=3, audio=99, default=10,
)


# ── 语音四桶互斥 ──────────────────────────────────────


@pytest.mark.parametrize("path,bucket", [
    ("/v1/audio/transcribe", "stt"),
    ("/v1/audio/transcribe/", "stt"),
    ("/v1/audio/transcribe/foo", "stt"),
])
def test_stt_bucket(path, bucket):
    assert classify_bucket(path, **_kw) == (bucket, 20)


@pytest.mark.parametrize("path,bucket", [
    ("/v1/audio/synthesize", "tts"),
    ("/v1/audio/synthesize/", "tts"),
    ("/v1/audio/synthesize/foo", "tts"),
])
def test_tts_bucket(path, bucket):
    assert classify_bucket(path, **_kw) == (bucket, 60)


@pytest.mark.parametrize("path", [
    "/v1/livekit/token",
    "/v1/livekit/token/foo",
    "/v1/livekit/future-endpoint",
])
def test_livekit_bucket(path):
    assert classify_bucket(path, **_kw) == ("livekit", 3)


def test_audio_is_fallback_not_stt_or_tts():
    """未来加 /v1/audio/upload 之类也不要误伤 stt/tts 配额"""
    assert classify_bucket("/v1/audio/upload", **_kw) == ("audio", 99)
    # prefix stt/tts 但字面不等 → 走 audio 兜底
    assert classify_bucket("/v1/audio/", **_kw) == ("audio", 99)


# ── 不跟其他桶串味 ────────────────────────────────────


def test_stt_not_confused_with_chat():
    """历史 /v1/audio/* → audio 桶；W5 S3 后 transcribe 独立成 stt"""
    # chat 桶不包含 audio/transcribe
    assert classify_bucket("/v1/audio/transcribe", **_kw)[0] != "chat"


def test_livekit_not_confused_with_chat():
    # /v1/livekit/* 不是 chat
    assert classify_bucket("/v1/livekit/token", **_kw)[0] != "chat"


def test_room_remains_chat_bucket():
    """/v1/room/* 历来是 chat 桶（D1 ack 端点）；不要被 livekit 分桶误伤"""
    assert classify_bucket("/v1/room/abc/ack", **_kw) == ("chat", 30)


# ── 默认分桶 ──────────────────────────────────────────


def test_unknown_path_goes_default():
    assert classify_bucket("/unknown/path", **_kw) == ("default", 10)
    assert classify_bucket("/", **_kw) == ("default", 10)


def test_admin_mcp_unchanged():
    assert classify_bucket("/admin/metrics", **_kw) == ("admin", 120)
    assert classify_bucket("/mcp/tools", **_kw) == ("mcp", 60)
    assert classify_bucket("/sse", **_kw) == ("mcp", 60)


# ── 独立配额（防串）──────────────────────────────────


def test_buckets_have_independent_quotas():
    """4 个语音桶各自的配额正确绑定，不被单个 audio 配额覆盖"""
    stt_bucket = classify_bucket("/v1/audio/transcribe", **_kw)
    tts_bucket = classify_bucket("/v1/audio/synthesize", **_kw)
    lk_bucket = classify_bucket("/v1/livekit/token", **_kw)
    audio_fallback = classify_bucket("/v1/audio/upload", **_kw)

    assert stt_bucket == ("stt", 20)
    assert tts_bucket == ("tts", 60)
    assert lk_bucket == ("livekit", 3)
    assert audio_fallback == ("audio", 99)
    # 四个配额互不相同 —— 确认 kw 没被错误传参
    assert len({stt_bucket[1], tts_bucket[1], lk_bucket[1], audio_fallback[1]}) == 4
