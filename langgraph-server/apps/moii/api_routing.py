"""路径路由辅助：根据 HTTP path 选择 auth token 桶与 rate-limit 桶。

抽到独立模块以便单测（不依赖 fastapi）。
实际配额 / token 由 main.py 在启动时通过 make_* 工厂闭包绑定。

W5 S3 (#101): rate limit 按场景拆（voice_proxy_design.md §6 / 硬规则 #7）：
    - stt       : HTTP /v1/audio/transcribe（重 — 本地 FunASR 推理占 CPU）
    - tts       : HTTP /v1/audio/synthesize（轻 — 走 edge-tts + Redis 缓存）
    - chat      : langgraph 对话链路
    - livekit   : /v1/livekit/token（防刷 room）
    - audio     : 兜底（未来新增的音频端点走这条）
"""

from __future__ import annotations

from typing import Callable


def classify_bucket(
    path: str,
    *,
    chat: int,
    admin: int,
    mcp: int,
    stt: int,
    tts: int,
    livekit: int,
    audio: int,
    default: int,
) -> tuple[str, int]:
    """按路径前缀返回 (桶名, 配额)。"""
    if path.startswith("/admin"):
        return "admin", admin
    if path.startswith("/mcp") or path in ("/sse", "/messages"):
        return "mcp", mcp
    # 语音四桶细分（voice_proxy_design §6）
    if path == "/v1/audio/transcribe" or path.startswith("/v1/audio/transcribe/"):
        return "stt", stt
    if path == "/v1/audio/synthesize" or path.startswith("/v1/audio/synthesize/"):
        return "tts", tts
    if path.startswith("/v1/livekit/"):
        return "livekit", livekit
    if path.startswith("/v1/audio"):
        return "audio", audio  # 未来新增的 /v1/audio/* 走兜底桶
    if (
        path.startswith("/v1/chat-messages")
        or path.startswith("/v1/agent/chat")
        or path.startswith("/v1/conversation")
        or path.startswith("/v1/session")
        or path.startswith("/v1/room")
    ):
        return "chat", chat
    return "default", default


def select_token(
    path: str,
    *,
    default_token: str,
    admin_token: str,
    mcp_token: str,
) -> str:
    """按路径前缀选 bearer token。"""
    if path.startswith("/admin"):
        return admin_token
    if path.startswith("/mcp") or path in ("/sse", "/messages"):
        return mcp_token
    return default_token
