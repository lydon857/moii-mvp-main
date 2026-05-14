"""场景 3：Auth 全链路集成测试。

验证：
- 完整登录流程（test-encrypt → login → Bearer → 响应）
- Token 缓存命中（登录只发生一次）
- 401 自动刷新重试
- 响应解密（HMAC-SHA256-STREAM-V1）
- auth 禁用透传
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json

import httpx
import pytest
import respx

from core.config import MENU_API_URL


async def test_auth_full_login_flow(monkeypatch):
    """test-encrypt → login → auth_request 携带 Bearer token。"""
    import apps.bot8p.tools.auth as auth_mod
    from apps.bot8p.tools.auth import auth_request

    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_ENABLED", True)
    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_USERNAME", "test-site-001")
    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_PASSWORD", "test-pass")

    with respx.mock:
        respx.post(f"{MENU_API_URL}/api/auth/test-encrypt").mock(
            return_value=httpx.Response(200, json={
                "code": 200,
                "data": {"password": "encrypted-pw", "timestamp": 1234567890},
            })
        )
        respx.post(f"{MENU_API_URL}/api/auth/login").mock(
            return_value=httpx.Response(200, json={
                "code": 200,
                "data": {"token": "test-jwt-token", "expires_in": 43200},
            })
        )
        route = respx.get(f"{MENU_API_URL}/api/goods/categories").mock(
            return_value=httpx.Response(200, json={
                "code": 200, "msg": "ok",
                "data": [{"id": 1, "name": "饮品"}],
            })
        )

        async with httpx.AsyncClient() as client:
            result = await auth_request(client, "GET", MENU_API_URL, "/api/goods/categories")

        assert result["code"] == 200
        assert result["data"] == [{"id": 1, "name": "饮品"}]
        req = route.calls[0].request
        assert req.headers["Authorization"] == "Bearer test-jwt-token"


async def test_token_cache_hit(monkeypatch):
    """连续两次 auth_request，登录只发生一次。"""
    import apps.bot8p.tools.auth as auth_mod
    from apps.bot8p.tools.auth import auth_request

    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_ENABLED", True)
    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_USERNAME", "test-site-001")
    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_PASSWORD", "test-pass")

    with respx.mock:
        login_call_count = 0

        def _count_login(request):
            nonlocal login_call_count
            login_call_count += 1
            return httpx.Response(200, json={
                "code": 200,
                "data": {"token": "cached-token", "expires_in": 43200},
            })

        respx.post(f"{MENU_API_URL}/api/auth/test-encrypt").mock(
            return_value=httpx.Response(200, json={
                "code": 200, "data": {"password": "epw", "timestamp": 1},
            })
        )
        respx.post(f"{MENU_API_URL}/api/auth/login").mock(side_effect=_count_login)
        respx.get(f"{MENU_API_URL}/api/goods/list").mock(
            return_value=httpx.Response(200, json={"code": 200, "data": []})
        )

        async with httpx.AsyncClient() as client:
            await auth_request(client, "GET", MENU_API_URL, "/api/goods/list")
            await auth_request(client, "GET", MENU_API_URL, "/api/goods/list")

        assert login_call_count == 1


async def test_401_auto_refresh_retry(monkeypatch):
    """业务接口返回 401 → 自动 invalidate → 重新登录 → 重试成功。"""
    import apps.bot8p.tools.auth as auth_mod
    from apps.bot8p.tools.auth import auth_request

    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_ENABLED", True)
    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_USERNAME", "test-site-001")
    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_PASSWORD", "test-pass")

    with respx.mock:
        respx.post(f"{MENU_API_URL}/api/auth/test-encrypt").mock(
            return_value=httpx.Response(200, json={
                "code": 200, "data": {"password": "epw", "timestamp": 1},
            })
        )

        login_count = 0

        def _login_handler(request):
            nonlocal login_count
            login_count += 1
            return httpx.Response(200, json={
                "code": 200,
                "data": {"token": f"token-v{login_count}", "expires_in": 43200},
            })

        respx.post(f"{MENU_API_URL}/api/auth/login").mock(side_effect=_login_handler)

        biz_call_count = 0

        def _biz_handler(request):
            nonlocal biz_call_count
            biz_call_count += 1
            if biz_call_count == 1:
                return httpx.Response(401, json={"code": 401, "msg": "token expired"})
            return httpx.Response(200, json={"code": 200, "data": {"ok": True}})

        respx.get(f"{MENU_API_URL}/api/manager/shift").mock(side_effect=_biz_handler)

        async with httpx.AsyncClient() as client:
            result = await auth_request(client, "GET", MENU_API_URL, "/api/manager/shift")

        assert result["data"]["ok"] is True
        assert login_count == 2
        assert biz_call_count == 2


async def test_response_decryption(monkeypatch):
    """加密信封应被正确解密。"""
    import apps.bot8p.tools.auth as auth_mod
    from apps.bot8p.tools.auth import auth_request

    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_ENABLED", True)
    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_USERNAME", "test-site-001")
    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_PASSWORD", "test-pass")

    token = "test-jwt-token"
    site_id = "test-site-001"
    path = "/api/goods/categories"
    method = "GET"
    plaintext = {"items": [{"id": 1, "name": "咖啡"}]}

    key_material = f"api-response|{token}|{site_id}"
    key = hashlib.sha256(key_material.encode()).digest()
    nonce = b"\x00" * 16
    plaintext_bytes = json.dumps(plaintext, ensure_ascii=False).encode("utf-8")
    # 匹配 _build_keystream：按 32 字节 block 递增 counter
    keystream_blocks = bytearray()
    counter = 0
    while len(keystream_blocks) < len(plaintext_bytes):
        counter_bytes = counter.to_bytes(4, "big")
        keystream_blocks.extend(hmac.new(key, nonce + counter_bytes, hashlib.sha256).digest())
        counter += 1
    keystream = bytes(keystream_blocks[: len(plaintext_bytes)])
    ciphertext = bytes(a ^ b for a, b in zip(plaintext_bytes, keystream))
    aad = f"{path}|{method}|resp-data-v1".encode("utf-8")
    tag = hmac.new(key, aad + nonce + ciphertext, hashlib.sha256).digest()

    envelope = {
        "alg": "HMAC-SHA256-STREAM-V1",
        "ver": "resp-data-v1",
        "nonce": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(ciphertext).decode(),
        "tag": base64.b64encode(tag).decode(),
    }

    with respx.mock:
        respx.post(f"{MENU_API_URL}/api/auth/test-encrypt").mock(
            return_value=httpx.Response(200, json={
                "code": 200, "data": {"password": "epw", "timestamp": 1},
            })
        )
        respx.post(f"{MENU_API_URL}/api/auth/login").mock(
            return_value=httpx.Response(200, json={
                "code": 200, "data": {"token": token, "expires_in": 43200},
            })
        )
        respx.get(f"{MENU_API_URL}/api/goods/categories").mock(
            return_value=httpx.Response(200, json={"code": 200, "data": envelope})
        )

        async with httpx.AsyncClient() as client:
            result = await auth_request(client, "GET", MENU_API_URL, "/api/goods/categories")

        assert result["data"] == plaintext


async def test_auth_disabled_passthrough(monkeypatch):
    """UPSTREAM_AUTH_ENABLED=False 时不携带 Authorization header。"""
    import apps.bot8p.tools.auth as auth_mod
    from apps.bot8p.tools.auth import auth_request

    monkeypatch.setattr(auth_mod, "UPSTREAM_AUTH_ENABLED", False)

    with respx.mock:
        route = respx.get(f"{MENU_API_URL}/api/goods/categories").mock(
            return_value=httpx.Response(200, json={"code": 200, "data": []})
        )

        async with httpx.AsyncClient() as client:
            result = await auth_request(client, "GET", MENU_API_URL, "/api/goods/categories")

        assert result["code"] == 200
        req = route.calls[0].request
        assert "Authorization" not in req.headers
