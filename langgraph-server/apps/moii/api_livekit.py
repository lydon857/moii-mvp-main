"""W4 H0 (#94) — LiveKit token 端点

POST /v1/livekit/token
Body: { "site_id": "store-1", "machine_no": "PC017" }
Resp: { "url": "ws://...", "token": "<jwt>", "room": "<room id>", "identity": "<participant id>" }

行为：
- LIVEKIT_ENABLED=false → 503（桌宠端按文档 §7 回退 HTTP /v1/audio/*）
- 缺 API key / secret → 500（部署没把凭证灌进去）
- room 由服务端按 site_id+machine_no 生成（多店隔离硬约束，客户端不得覆盖）
- token TTL 由 LIVEKIT_TOKEN_TTL_SEC 控制
- can_publish + can_subscribe 都开（桌宠既要送麦也要收 TTS 流）

安全（W4 H0 review fix）：
- 不接受客户端传入 room（避免任意客户端加任意房间）
- 部署配 UPSTREAM_AUTH_USERNAME 时强校 site_id 一致（沿用 dify_compat.validate_site_id
  的多店隔离语义；防跨店冒用）

LiveKit Agent 不在本端点签 token —— Agent 用自己的 worker token（J1 已实装）。
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import timedelta

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from core.config import (
    LIVEKIT_API_KEY,
    LIVEKIT_API_SECRET,
    LIVEKIT_DEFAULT_ROOM_PREFIX,
    LIVEKIT_ENABLED,
    LIVEKIT_TOKEN_TTL_SEC,
    LIVEKIT_URL,
    UPSTREAM_AUTH_USERNAME,
)

logger = logging.getLogger(__name__)
router = APIRouter()


_SAFE = re.compile(r"[^a-zA-Z0-9_-]")


def _slug(s: str) -> str:
    """LiveKit room name / identity 限制 ASCII，把 site_id/machine_no 里的非法字符兜底。"""
    return _SAFE.sub("-", (s or "").strip())[:40] or "anon"


def build_room_name(site_id: str, machine_no: str, prefix: str = LIVEKIT_DEFAULT_ROOM_PREFIX) -> str:
    """room id 形如 ``moii-store1-PC017``；多店隔离 + 调试可读。"""
    return f"{prefix}-{_slug(site_id)}-{_slug(machine_no)}"


def build_identity(site_id: str, machine_no: str) -> str:
    """participant identity；同 room 多 tab 各一个 uuid 后缀，避免 LiveKit 互踢。"""
    return f"{_slug(site_id)}-{_slug(machine_no)}-{uuid.uuid4().hex[:8]}"


class TokenRequest(BaseModel):
    # extra="forbid"：客户端传 room / 其他字段 → 422 拒绝；防 smuggling
    model_config = ConfigDict(extra="forbid")

    site_id: str = Field(..., description="门店 id（必须与部署 UPSTREAM_AUTH_USERNAME 一致）")
    machine_no: str = Field(..., description="客户机号 / 桌宠安装机器号")


class TokenResponse(BaseModel):
    url: str
    token: str
    room: str
    identity: str
    expires_at: int  # epoch 秒


@router.post("/v1/livekit/token", response_model=TokenResponse)
async def issue_token(req: TokenRequest):
    if not LIVEKIT_ENABLED:
        return JSONResponse(
            {
                "error": "LiveKit disabled",
                "hint": "set LIVEKIT_ENABLED=true and provide LIVEKIT_API_KEY/SECRET",
            },
            status_code=503,
        )
    if not (LIVEKIT_API_KEY and LIVEKIT_API_SECRET):
        return JSONResponse(
            {"error": "LiveKit credentials missing on server"},
            status_code=500,
        )
    if not req.site_id or not req.machine_no:
        return JSONResponse(
            {"error": "site_id and machine_no are required"},
            status_code=400,
        )

    # 多店隔离硬约束：部署配了 UPSTREAM_AUTH_USERNAME 时，请求 site_id 必须一致
    # 与 dify_compat.validate_site_id 同语义。不一致拒绝，防跨店冒用拿别店 room token
    deploy_site_id = (UPSTREAM_AUTH_USERNAME or "").strip()
    if deploy_site_id and req.site_id.strip() != deploy_site_id:
        logger.warning(
            "LiveKit token rejected: site_id mismatch req=%s deploy=%s machine=%s",
            req.site_id, deploy_site_id, req.machine_no,
        )
        return JSONResponse(
            {"error": "site_id 不一致；拒绝签发跨店 token"},
            status_code=400,
        )

    try:
        from livekit import api as lk_api  # type: ignore
    except ImportError:
        logger.exception("livekit-api 未安装")
        return JSONResponse(
            {
                "error": "livekit-api not installed",
                "hint": "pip install livekit-api",
            },
            status_code=500,
        )

    # room 强制按 site+machine 生成；客户端不得覆盖（W4 H0 review fix）
    room = build_room_name(req.site_id, req.machine_no)
    identity = build_identity(req.site_id, req.machine_no)
    expires_at = int(time.time()) + LIVEKIT_TOKEN_TTL_SEC

    try:
        token = (
            lk_api.AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
            .with_identity(identity)
            .with_name(f"{req.site_id}/{req.machine_no}")
            .with_ttl(timedelta(seconds=LIVEKIT_TOKEN_TTL_SEC))
            .with_grants(
                lk_api.VideoGrants(
                    room_join=True,
                    room=room,
                    can_publish=True,
                    can_subscribe=True,
                )
            )
            .to_jwt()
        )
    except Exception:
        logger.exception("LiveKit token 签发失败 site=%s machine=%s", req.site_id, req.machine_no)
        return JSONResponse({"error": "token sign failed"}, status_code=500)

    logger.info(
        "LiveKit token issued site=%s machine=%s room=%s identity=%s ttl=%ss",
        req.site_id, req.machine_no, room, identity, LIVEKIT_TOKEN_TTL_SEC,
    )
    return {
        "url": LIVEKIT_URL,
        "token": token,
        "room": room,
        "identity": identity,
        "expires_at": expires_at,
    }
