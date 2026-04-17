"""上游商品/订单 API 认证 — 登录 + token 缓存 + 响应解密。

认证流程（对齐《商品 API 认证.md》）：
1. POST /api/auth/test-encrypt 获取加密密码（或本地计算）
2. POST /api/auth/login → token（12h 有效）
3. 业务请求带 Authorization: Bearer <token>
4. 响应 data 字段为 HMAC-SHA256-STREAM-V1 密文信封，需解密

当 UPSTREAM_AUTH_ENABLED=False（未配置凭证）时，所有函数透传，
兼容 mock-api-menu 无认证模式。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time

import httpx

from core.config import (
    MENU_API_URL,
    UPSTREAM_AUTH_ENABLED,
    UPSTREAM_AUTH_PASSWORD,
    UPSTREAM_AUTH_USERNAME,
)
from apps.moii.tools.http_helper import request_upstream
from engine.tool_registry import BusinessError, UpstreamError

logger = logging.getLogger(__name__)

# ── 密码加密 ──────────────────────────────────────────────


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _sha256_bytes(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def _build_login_salt(username: str, timestamp: int) -> str:
    ts = str(timestamp)
    odd_part = ts[0::2]       # 正序奇数位 (1,3,5,7,9)
    even_part = ts[1::2][::-1]  # 倒序偶数位 (10,8,6,4,2)
    return f"{username}{odd_part}{even_part}ydmy"


def _encrypt_password(password: str, username: str, timestamp: int) -> str:
    first_hash = _sha256_hex(password)
    salt = _build_login_salt(username, timestamp)
    return _sha256_hex(f"{first_hash}{salt}")


# ── 响应解密 ──────────────────────────────────────────────


def _hmac_sha256(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def _build_keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = bytearray()
    counter = 0
    while len(blocks) < length:
        counter_bytes = counter.to_bytes(4, "big")
        blocks.extend(_hmac_sha256(key, nonce + counter_bytes))
        counter += 1
    return bytes(blocks[:length])


def _xor_bytes(left: bytes, right: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(left, right))


def decrypt_response(
    envelope: dict, token: str, site_id: str, path: str, method: str,
) -> object:
    """解密业务接口返回的密文信封。"""
    if envelope.get("alg") != "HMAC-SHA256-STREAM-V1":
        raise ValueError(f"不支持的响应加密算法: {envelope.get('alg')}")
    if envelope.get("ver") != "resp-data-v1":
        raise ValueError(f"不支持的响应加密版本: {envelope.get('ver')}")

    key_material = f"api-response|{token}|{site_id}"
    key = _sha256_bytes(key_material)
    nonce = base64.b64decode(envelope["nonce"])
    ciphertext = base64.b64decode(envelope["ciphertext"])
    tag = base64.b64decode(envelope["tag"])

    # 验证完整性
    aad = f"{path}|{method.upper()}|resp-data-v1".encode("utf-8")
    expected_tag = _hmac_sha256(key, aad + nonce + ciphertext)
    if not hmac.compare_digest(expected_tag, tag):
        raise ValueError("响应密文校验失败（tag 不匹配）")

    keystream = _build_keystream(key, nonce, len(ciphertext))
    plaintext = _xor_bytes(ciphertext, keystream)
    return json.loads(plaintext.decode("utf-8"))


# ── Token 管理 ────────────────────────────────────────────

_token: str | None = None
_token_expires_at: float = 0.0
_token_lock: asyncio.Lock | None = None


def _get_lock() -> asyncio.Lock:
    global _token_lock
    if _token_lock is None:
        _token_lock = asyncio.Lock()
    return _token_lock


async def _login(client: httpx.AsyncClient) -> tuple[str, float]:
    """登录获取 token，返回 (token, expires_at_monotonic)。"""
    global _token, _token_expires_at

    timestamp = int(time.time())
    password = _encrypt_password(
        UPSTREAM_AUTH_PASSWORD, UPSTREAM_AUTH_USERNAME, timestamp,
    )

    resp = await client.post(
        f"{MENU_API_URL}/api/auth/login",
        json={
            "username": UPSTREAM_AUTH_USERNAME,
            "password": password,
            "timestamp": timestamp,
        },
        timeout=10.0,
    )
    if resp.status_code != 200:
        raise UpstreamError(
            f"上游登录失败 HTTP {resp.status_code}: {resp.text[:200]}",
            tool_name="upstream_auth",
        )

    data = resp.json()
    if data.get("code") != 200:
        raise UpstreamError(
            f"上游登录业务错误: {data.get('msg', '未知')}",
            tool_name="upstream_auth",
        )

    token_data = data["data"]
    token = token_data["token"]
    expires_in = token_data.get("expires_in", 43200)
    # 提前 5 分钟刷新
    expires_at = time.monotonic() + expires_in - 300

    _token = token
    _token_expires_at = expires_at
    logger.info("上游 token 获取成功，有效期 %ds", expires_in)
    return token, expires_at


async def get_token(client: httpx.AsyncClient) -> str:
    """获取缓存的 token，过期自动刷新。"""
    global _token, _token_expires_at
    if _token and time.monotonic() < _token_expires_at:
        return _token
    async with _get_lock():
        # double-check
        if _token and time.monotonic() < _token_expires_at:
            return _token
        token, _ = await _login(client)
        return token


def invalidate_token() -> None:
    """强制失效，下次请求时重新登录。"""
    global _token, _token_expires_at
    _token = None
    _token_expires_at = 0.0


# ── 带认证的请求包装 ──────────────────────────────────────


def _is_encrypted_envelope(data: object) -> bool:
    """判断响应 data 是否为密文信封。"""
    return isinstance(data, dict) and data.get("alg") == "HMAC-SHA256-STREAM-V1"


async def auth_request(
    client: httpx.AsyncClient,
    method: str,
    base_url: str,
    path: str,
    **kwargs,
) -> dict:
    """带认证 + 自动解密的上游请求。

    auth 未启用时直接透传给 request_upstream。
    """
    if not UPSTREAM_AUTH_ENABLED:
        return await request_upstream(client, method, base_url, path, **kwargs)

    token = await get_token(client)
    headers = kwargs.pop("headers", {}) or {}
    headers["Authorization"] = f"Bearer {token}"
    kwargs["headers"] = headers

    try:
        result = await request_upstream(client, method, base_url, path, **kwargs)
    except BusinessError as e:
        # 401 → token 可能过期，刷新重试一次
        if getattr(e, "status_code", None) == 401:
            logger.info("上游 401，刷新 token 重试")
            invalidate_token()
            token = await get_token(client)
            kwargs["headers"]["Authorization"] = f"Bearer {token}"
            result = await request_upstream(client, method, base_url, path, **kwargs)
        else:
            raise

    # 解密响应 data 字段
    if isinstance(result, dict) and _is_encrypted_envelope(result.get("data")):
        site_id = UPSTREAM_AUTH_USERNAME
        try:
            result["data"] = decrypt_response(
                result["data"], token, site_id, path, method,
            )
        except Exception:
            logger.exception("上游响应解密失败 path=%s", path)
            raise UpstreamError(
                f"{path} 响应解密失败", tool_name="upstream_auth",
            )

    return result
