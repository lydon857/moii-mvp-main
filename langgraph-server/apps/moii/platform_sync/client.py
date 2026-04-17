"""平台同步 HTTP 客户端 + HMAC-SHA256 签名协议。

签名协议（v1，提前锁死以便平台侧开发对齐）：
  headers:
    X-Site-Id:   <site_id>
    X-Timestamp: <unix_ms>
    X-Signature: HMAC_SHA256(
                     PLATFORM_SIGN_KEY,
                     f"{site_id}\n{timestamp}\n{sha256(body_bytes)}"
                 ).hexdigest()
  body:
    {"items": [...], "batch_id": "<uuid>", "schema_version": 1}

W3 只做协议与签名；真跑 HTTP 等 W4 平台侧端点就绪。
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
import uuid
from typing import Any

import httpx

from core.config import (
    PLATFORM_SIGN_KEY,
    PLATFORM_SYNC_ENABLED,
    PLATFORM_SYNC_URL,
)

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1


def sign_request(site_id: str, timestamp_ms: int, body_bytes: bytes, sign_key: str) -> str:
    """纯函数签名：HMAC-SHA256(sign_key, f"{site_id}\\n{ts}\\n{sha256(body)}")

    抽成纯函数方便单测，也方便平台侧用同一规则验签。
    """
    body_sha = hashlib.sha256(body_bytes).hexdigest()
    message = f"{site_id}\n{timestamp_ms}\n{body_sha}".encode("utf-8")
    return hmac.new(sign_key.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _build_batch_body(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "batch_id": str(uuid.uuid4()),
        "schema_version": SCHEMA_VERSION,
        "items": items,
    }


class PlatformSyncClient:
    """平台同步 HTTP 客户端。

    - 未启用 / URL / KEY 缺失时 post_batch 直接 return skipped，不访问网络。
    - 真跑时用 httpx.AsyncClient，失败由调用方决定重试/回写错误。
    """

    def __init__(
        self,
        *,
        url: str | None = None,
        sign_key: str | None = None,
        timeout: float = 10.0,
    ):
        self.url = url if url is not None else PLATFORM_SYNC_URL
        self.sign_key = sign_key if sign_key is not None else PLATFORM_SIGN_KEY
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return bool(PLATFORM_SYNC_ENABLED and self.url and self.sign_key)

    async def post_batch(
        self,
        resource: str,
        site_id: str,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """推送一批 items 到 /v1/sync/<resource>。

        W3 未启用时直接 skip；启用后走 HMAC 签名 + POST。
        """
        if not self.enabled:
            logger.debug(
                "platform_sync disabled, skip %s batch size=%d site=%s",
                resource, len(items), site_id,
            )
            return {"skipped": True, "reason": "disabled"}

        if not site_id:
            return {"skipped": True, "reason": "no_site_id"}

        body = _build_batch_body(items)
        import json
        body_bytes = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ts_ms = int(time.time() * 1000)
        signature = sign_request(site_id, ts_ms, body_bytes, self.sign_key)

        endpoint = f"{self.url.rstrip('/')}/v1/sync/{resource}"
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "X-Site-Id": site_id,
            "X-Timestamp": str(ts_ms),
            "X-Signature": signature,
        }

        async with httpx.AsyncClient(timeout=self.timeout) as hc:
            resp = await hc.post(endpoint, content=body_bytes, headers=headers)
            resp.raise_for_status()
            return resp.json()
