"""bot8p 专用上游 API 鉴权 — test-encrypt + login + token 缓存 + 响应解密。

与 moii 的 upstream_auth.py 的关键区别：
- 密码加密走上游 /api/auth/test-encrypt（不本地算 SHA256），严格按
  《商品 API 认证.md》规定的双步流程：test-encrypt → login。
- bot8p 持有独立的进程内 token 缓存，与 moii 完全解耦；moii 顾客侧
  不受影响。

UPSTREAM_AUTH_ENABLED=False 时透传，兼容 mock-api-menu 无认证模式。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Any

import httpx

from apps.bot8p.auth_operator import _CURRENT_OPERATOR
from core.config import (
    MENU_API_URL,
    UPSTREAM_AUTH_ENABLED,
    UPSTREAM_AUTH_PASSWORD,
    UPSTREAM_AUTH_USERNAME,
)
from core.upstream_http import request_upstream
from engine.tool_registry import BusinessError, UpstreamError

logger = logging.getLogger(__name__)


# ── 响应解密 ──────────────────────────────────────────────


def _sha256_bytes(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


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
    envelope: dict[str, Any], token: str, site_id: str, path: str, method: str,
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

    aad = f"{path}|{method.upper()}|resp-data-v1".encode("utf-8")
    expected_tag = _hmac_sha256(key, aad + nonce + ciphertext)
    if not hmac.compare_digest(expected_tag, tag):
        raise ValueError("响应密文校验失败（tag 不匹配）")

    keystream = _build_keystream(key, nonce, len(ciphertext))
    plaintext = _xor_bytes(ciphertext, keystream)
    return json.loads(plaintext.decode("utf-8"))


# ── Token 管理（bot8p 独立缓存，按 site_id 分槽） ──────────
#
# M2-T1.E：单 token 槽 → per-store dict（键 = site_id）。
# - 无 operator scope（moii / 单店调试）：键 = UPSTREAM_AUTH_USERNAME，行为同 M1。
# - system operator scope（背景告警）：键 = scope.store_ids[0]，按店隔离 token。
# 真正的「按店读 bot8p_store_credentials + credentials 解密 + scope 重算 + U9 吊销」
# 收口在 M2-T3 Task F —— 见 _acquire_token 的 M2-T3 seam 注释。

# site_id → (token, expires_at_monotonic)
_token_cache: dict[str, tuple[str, float]] = {}
_token_lock: asyncio.Lock = asyncio.Lock()


def _resolve_site_id() -> str:
    """选取本次请求的 site_id：system scope 取单店，否则回退 M1 单 env 路径。

    必须读 M1 共享的 _CURRENT_OPERATOR（operator_scope 设置的同一 ContextVar，DEC-A），
    不可调 current_operator()（未设 scope 时它 assert 抛错）。
    """
    scope = _CURRENT_OPERATOR.get()
    if scope is not None and scope.role == "system":
        return scope.store_ids[0]
    return UPSTREAM_AUTH_USERNAME


async def _acquire_token(
    client: httpx.AsyncClient, site_id: str,
) -> tuple[str, float]:
    """获取指定 site_id 的上游 token —— 返回 (token, expires_at_monotonic)。

    M2-T1 范围：仅 M1 单 env 登录流程（test-encrypt → login，用 env 凭据）。
    M2-T3 Task F seam：此处将改为按 site_id 读 bot8p_store_credentials、经
    credentials.decrypt_token 解出该店凭据后再登录（+ scope 重算 + U9 上游吊销）。
    当前 site_id 仅用于缓存分槽，登录仍走 env 凭据，不读 DB。
    """
    return await _login(client)


async def _test_encrypt(
    client: httpx.AsyncClient, username: str, password_plain: str,
) -> tuple[str, int]:
    """调上游 /api/auth/test-encrypt → (encrypted_password, timestamp)。"""
    resp = await client.post(
        f"{MENU_API_URL}/api/auth/test-encrypt",
        json={"username": username, "password": password_plain},
        timeout=10.0,
    )
    if resp.status_code != 200:
        raise UpstreamError(
            f"上游 test-encrypt 失败 HTTP {resp.status_code}: {resp.text[:200]}",
            tool_name="bot8p_auth",
        )
    body = resp.json()
    if body.get("code") != 200:
        raise UpstreamError(
            f"上游 test-encrypt 业务错误: {body.get('msg', '未知')}",
            tool_name="bot8p_auth",
        )
    data = body["data"]
    return data["password"], data["timestamp"]


async def _login(client: httpx.AsyncClient) -> tuple[str, float]:
    """登录获取 token，返回 (token, expires_at_monotonic)。

    流程：先调 /api/auth/test-encrypt 拿二次加密密码 + timestamp，
    再调 /api/auth/login 用上游算出来的密码完成登录。
    """
    encrypted_password, timestamp = await _test_encrypt(
        client, UPSTREAM_AUTH_USERNAME, UPSTREAM_AUTH_PASSWORD,
    )

    resp = await client.post(
        f"{MENU_API_URL}/api/auth/login",
        json={
            "username": UPSTREAM_AUTH_USERNAME,
            "password": encrypted_password,
            "timestamp": timestamp,
        },
        timeout=10.0,
    )
    if resp.status_code != 200:
        raise UpstreamError(
            f"上游登录失败 HTTP {resp.status_code}: {resp.text[:200]}",
            tool_name="bot8p_auth",
        )

    data = resp.json()
    if data.get("code") != 200:
        raise UpstreamError(
            f"上游登录业务错误: {data.get('msg', '未知')}",
            tool_name="bot8p_auth",
        )

    token_data = data["data"]
    token = token_data["token"]
    expires_in = token_data.get("expires_in", 43200)
    # 提前 5 分钟刷新
    expires_at = time.monotonic() + expires_in - 300

    logger.info("bot8p 上游 token 获取成功，有效期 %ds", expires_in)
    return token, expires_at


async def get_token(client: httpx.AsyncClient) -> str:
    """获取当前 site_id 对应的缓存 token，过期自动刷新（按店分槽）。"""
    site_id = _resolve_site_id()
    cached = _token_cache.get(site_id)
    if cached and time.monotonic() < cached[1]:
        return cached[0]
    async with _token_lock:
        # double-check
        cached = _token_cache.get(site_id)
        if cached and time.monotonic() < cached[1]:
            return cached[0]
        token, expires_at = await _acquire_token(client, site_id)
        _token_cache[site_id] = (token, expires_at)
        return token


def invalidate_token() -> None:
    """强制失效当前 site_id 的缓存槽，下次请求时重新登录。"""
    _token_cache.pop(_resolve_site_id(), None)


# ── 带认证的请求包装 ──────────────────────────────────────


def _is_encrypted_envelope(data: object) -> bool:
    """判断响应 data 是否为密文信封。"""
    return isinstance(data, dict) and data.get("alg") == "HMAC-SHA256-STREAM-V1"


async def auth_request(
    client: httpx.AsyncClient,
    method: str,
    base_url: str,
    path: str,
    **kwargs: Any,
) -> dict[str, Any]:
    """bot8p 专用的带认证 + 自动解密上游请求。

    auth 未启用时直接透传给 request_upstream（兼容 mock-api-menu）。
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
            logger.info("bot8p 上游 401，刷新 token 重试")
            invalidate_token()
            token = await get_token(client)
            kwargs["headers"]["Authorization"] = f"Bearer {token}"
            result = await request_upstream(client, method, base_url, path, **kwargs)
        else:
            raise

    # 解密响应 data 字段
    if isinstance(result, dict) and _is_encrypted_envelope(result.get("data")):
        site_id = _resolve_site_id()
        try:
            result["data"] = decrypt_response(
                result["data"], token, site_id, path, method,
            )
        except Exception:
            logger.exception("bot8p 上游响应解密失败 path=%s", path)
            raise UpstreamError(
                f"{path} 响应解密失败", tool_name="bot8p_auth",
            )

    return result
