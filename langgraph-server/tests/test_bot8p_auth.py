"""bot8p.tools.auth 单元测试。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.bot8p.tools.auth import (
    _build_keystream,
    _hmac_sha256,
    _sha256_bytes,
    _xor_bytes,
    decrypt_response,
    get_token,
    invalidate_token,
)
from engine.tool_registry import BusinessError, UpstreamError


# ── 测试辅助：构造有效信封 ──────────────────────────────────


def _make_envelope(plaintext: dict, token: str, site_id: str, path: str, method: str) -> dict:
    """构造一个合法的 HMAC-SHA256-STREAM-V1 加密信封。"""
    key_material = f"api-response|{token}|{site_id}"
    key = _sha256_bytes(key_material)
    nonce = b"test-nonce-123456"
    plaintext_bytes = json.dumps(plaintext, ensure_ascii=False).encode("utf-8")
    keystream = _build_keystream(key, nonce, len(plaintext_bytes))
    ciphertext = _xor_bytes(plaintext_bytes, keystream)
    aad = f"{path}|{method.upper()}|resp-data-v1".encode("utf-8")
    tag = _hmac_sha256(key, aad + nonce + ciphertext)
    return {
        "alg": "HMAC-SHA256-STREAM-V1",
        "ver": "resp-data-v1",
        "nonce": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(ciphertext).decode(),
        "tag": base64.b64encode(tag).decode(),
    }


# ── decrypt_response 纯函数测试 ──────────────────────────────


class TestDecryptResponse:
    TOKEN = "test-token-abc"
    SITE = "site-001"
    PATH = "/api/manager/revenue-stats"
    METHOD = "GET"

    def test_roundtrip(self):
        plaintext = {"sales_amount": 50000, "currency": "CNY"}
        envelope = _make_envelope(plaintext, self.TOKEN, self.SITE, self.PATH, self.METHOD)
        result = decrypt_response(envelope, self.TOKEN, self.SITE, self.PATH, self.METHOD)
        assert result == plaintext

    def test_roundtrip_nested(self):
        plaintext = {"data": {"items": [{"name": "可乐", "price": 300}]}}
        envelope = _make_envelope(plaintext, self.TOKEN, self.SITE, self.PATH, self.METHOD)
        result = decrypt_response(envelope, self.TOKEN, self.SITE, self.PATH, self.METHOD)
        assert result == plaintext

    def test_wrong_alg_raises(self):
        envelope = _make_envelope({"k": "v"}, self.TOKEN, self.SITE, self.PATH, self.METHOD)
        envelope["alg"] = "UNSUPPORTED"
        with pytest.raises(ValueError, match="不支持的响应加密算法"):
            decrypt_response(envelope, self.TOKEN, self.SITE, self.PATH, self.METHOD)

    def test_wrong_ver_raises(self):
        envelope = _make_envelope({"k": "v"}, self.TOKEN, self.SITE, self.PATH, self.METHOD)
        envelope["ver"] = "wrong-ver"
        with pytest.raises(ValueError, match="不支持的响应加密版本"):
            decrypt_response(envelope, self.TOKEN, self.SITE, self.PATH, self.METHOD)

    def test_tampered_ciphertext_raises(self):
        envelope = _make_envelope({"k": "v"}, self.TOKEN, self.SITE, self.PATH, self.METHOD)
        raw = base64.b64decode(envelope["ciphertext"])
        tampered = bytes([raw[0] ^ 0xFF]) + raw[1:]
        envelope["ciphertext"] = base64.b64encode(tampered).decode()
        with pytest.raises(ValueError, match="tag 不匹配"):
            decrypt_response(envelope, self.TOKEN, self.SITE, self.PATH, self.METHOD)

    def test_tampered_tag_raises(self):
        envelope = _make_envelope({"k": "v"}, self.TOKEN, self.SITE, self.PATH, self.METHOD)
        raw_tag = base64.b64decode(envelope["tag"])
        tampered = bytes([raw_tag[0] ^ 0xFF]) + raw_tag[1:]
        envelope["tag"] = base64.b64encode(tampered).decode()
        with pytest.raises(ValueError, match="tag 不匹配"):
            decrypt_response(envelope, self.TOKEN, self.SITE, self.PATH, self.METHOD)


# ── token 管理测试 ───────────────────────────────────────────


class TestTokenManagement:
    @pytest.mark.asyncio
    async def test_get_token_returns_cached(self):
        import apps.bot8p.tools.auth as auth_mod

        auth_mod._token = "cached-token"
        auth_mod._token_expires_at = time.monotonic() + 3600
        with patch.object(auth_mod, "_login", new_callable=AsyncMock) as mock_login:
            result = await get_token(MagicMock())
            assert result == "cached-token"
            mock_login.assert_not_called()

    @pytest.mark.asyncio
    async def test_get_token_refreshes_when_expired(self):
        import apps.bot8p.tools.auth as auth_mod

        auth_mod._token = "old-token"
        auth_mod._token_expires_at = time.monotonic() - 100
        with patch.object(auth_mod, "_login", new_callable=AsyncMock, return_value=("new-token", time.monotonic() + 3600)):
            result = await get_token(MagicMock())
            assert result == "new-token"

    @pytest.mark.asyncio
    async def test_invalidate_token_clears_cache(self):
        import apps.bot8p.tools.auth as auth_mod

        auth_mod._token = "some-token"
        auth_mod._token_expires_at = time.monotonic() + 3600
        invalidate_token()
        assert auth_mod._token is None
        assert auth_mod._token_expires_at == 0.0


# ── auth_request 集成测试 ────────────────────────────────────


class TestAuthRequest:
    @pytest.mark.asyncio
    async def test_auth_disabled_passthrough(self):
        import apps.bot8p.tools.auth as auth_mod

        mock_result = {"code": 200, "data": {"ok": True}}
        with (
            patch.object(auth_mod, "UPSTREAM_AUTH_ENABLED", False),
            patch("apps.bot8p.tools.auth.request_upstream", new_callable=AsyncMock, return_value=mock_result) as mock_req,
        ):
            result = await auth_mod.auth_request(MagicMock(), "GET", "http://api", "/test")
            assert result == mock_result
            mock_req.assert_called_once()

    @pytest.mark.asyncio
    async def test_auth_enabled_adds_bearer_header(self):
        import apps.bot8p.tools.auth as auth_mod

        mock_result = {"code": 200, "data": {"ok": True}}
        with (
            patch.object(auth_mod, "UPSTREAM_AUTH_ENABLED", True),
            patch.object(auth_mod, "UPSTREAM_AUTH_USERNAME", "site-001"),
            patch.object(auth_mod, "UPSTREAM_AUTH_PASSWORD", "pass"),
            patch("apps.bot8p.tools.auth.request_upstream", new_callable=AsyncMock, return_value=mock_result) as mock_req,
        ):
            auth_mod._token = "my-token"
            auth_mod._token_expires_at = time.monotonic() + 3600
            result = await auth_mod.auth_request(MagicMock(), "GET", "http://api", "/test")
            assert result == mock_result
            call_kwargs = mock_req.call_args
            assert call_kwargs[1]["headers"]["Authorization"] == "Bearer my-token"

    @pytest.mark.asyncio
    async def test_401_retries_once(self):
        import apps.bot8p.tools.auth as auth_mod

        error_401 = BusinessError("Unauthorized", tool_name="test")
        error_401.status_code = 401
        mock_success = {"code": 200, "data": {"ok": True}}

        with (
            patch.object(auth_mod, "UPSTREAM_AUTH_ENABLED", True),
            patch.object(auth_mod, "UPSTREAM_AUTH_USERNAME", "site-001"),
            patch.object(auth_mod, "UPSTREAM_AUTH_PASSWORD", "pass"),
            patch("apps.bot8p.tools.auth.request_upstream", new_callable=AsyncMock, side_effect=[error_401, mock_success]),
            patch.object(auth_mod, "invalidate_token") as mock_inv,
            patch.object(auth_mod, "get_token", new_callable=AsyncMock, return_value="new-token"),
        ):
            auth_mod._token = "expired"
            auth_mod._token_expires_at = time.monotonic() + 3600
            result = await auth_mod.auth_request(MagicMock(), "GET", "http://api", "/test")
            assert result == mock_success
            mock_inv.assert_called_once()

    @pytest.mark.asyncio
    async def test_non_401_error_propagates(self):
        import apps.bot8p.tools.auth as auth_mod

        error_403 = BusinessError("Forbidden", tool_name="test")
        error_403.status_code = 403

        with (
            patch.object(auth_mod, "UPSTREAM_AUTH_ENABLED", True),
            patch.object(auth_mod, "UPSTREAM_AUTH_USERNAME", "site-001"),
            patch.object(auth_mod, "UPSTREAM_AUTH_PASSWORD", "pass"),
            patch("apps.bot8p.tools.auth.request_upstream", new_callable=AsyncMock, side_effect=error_403),
            patch.object(auth_mod, "get_token", new_callable=AsyncMock, return_value="tok"),
        ):
            auth_mod._token = "tok"
            auth_mod._token_expires_at = time.monotonic() + 3600
            with pytest.raises(BusinessError):
                await auth_mod.auth_request(MagicMock(), "GET", "http://api", "/test")

    @pytest.mark.asyncio
    async def test_decrypts_envelope(self):
        import apps.bot8p.tools.auth as auth_mod

        token = "decrypt-token"
        site = "site-001"
        path = "/api/test"
        plaintext = {"sales": 12345}
        envelope = _make_envelope(plaintext, token, site, path, "GET")
        mock_result = {"code": 200, "data": envelope}

        with (
            patch.object(auth_mod, "UPSTREAM_AUTH_ENABLED", True),
            patch.object(auth_mod, "UPSTREAM_AUTH_USERNAME", site),
            patch("apps.bot8p.tools.auth.request_upstream", new_callable=AsyncMock, return_value=mock_result),
        ):
            auth_mod._token = token
            auth_mod._token_expires_at = time.monotonic() + 3600
            result = await auth_mod.auth_request(MagicMock(), "GET", "http://api", path)
            assert result["data"] == plaintext


# ── _login / _test_encrypt 错误路径测试 ─────────────────────


class TestLoginErrors:
    @pytest.mark.asyncio
    async def test_login_test_encrypt_http_error(self):
        """_test_encrypt HTTP 非 200 → UpstreamError。"""
        import apps.bot8p.tools.auth as auth_mod

        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.text = "Internal Server Error"

        mock_client = MagicMock()
        mock_client.post = AsyncMock(return_value=mock_resp)

        with pytest.raises(UpstreamError, match="test-encrypt"):
            await auth_mod._test_encrypt(mock_client, "user", "pass")

    @pytest.mark.asyncio
    async def test_login_test_encrypt_business_error(self):
        """_test_encrypt code!=200 → UpstreamError。"""
        import apps.bot8p.tools.auth as auth_mod

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"code": 500, "msg": "内部错误"}

        mock_client = MagicMock()
        mock_client.post = AsyncMock(return_value=mock_resp)

        with pytest.raises(UpstreamError, match="test-encrypt"):
            await auth_mod._test_encrypt(mock_client, "user", "pass")

    @pytest.mark.asyncio
    async def test_login_login_http_error(self):
        """_login 的 login 请求 HTTP 失败 → UpstreamError。"""
        import apps.bot8p.tools.auth as auth_mod

        # _test_encrypt 成功
        encrypt_resp = MagicMock()
        encrypt_resp.status_code = 200
        encrypt_resp.json.return_value = {
            "code": 200,
            "data": {"password": "encrypted-pw", "timestamp": 12345},
        }
        # login 请求失败
        login_resp = MagicMock()
        login_resp.status_code = 500
        login_resp.text = "Server Error"

        mock_client = MagicMock()
        mock_client.post = AsyncMock(side_effect=[encrypt_resp, login_resp])

        with (
            patch.object(auth_mod, "UPSTREAM_AUTH_USERNAME", "user"),
            patch.object(auth_mod, "UPSTREAM_AUTH_PASSWORD", "pass"),
        ):
            with pytest.raises(UpstreamError, match="登录失败"):
                await auth_mod._login(mock_client)

    @pytest.mark.asyncio
    async def test_auth_request_decrypt_envelope_failure(self):
        """auth_request 解密信封失败 → UpstreamError。"""
        import apps.bot8p.tools.auth as auth_mod

        token = "test-token"
        site = "site-001"
        path = "/api/test"
        # 构造合法信封然后篡改 ciphertext
        envelope = _make_envelope({"k": "v"}, token, site, path, "GET")
        raw_ct = base64.b64decode(envelope["ciphertext"])
        tampered_ct = bytes([raw_ct[0] ^ 0xFF]) + raw_ct[1:]
        envelope["ciphertext"] = base64.b64encode(tampered_ct).decode()

        mock_result = {"code": 200, "data": envelope}

        with (
            patch.object(auth_mod, "UPSTREAM_AUTH_ENABLED", True),
            patch.object(auth_mod, "UPSTREAM_AUTH_USERNAME", site),
            patch("apps.bot8p.tools.auth.request_upstream", new_callable=AsyncMock, return_value=mock_result),
        ):
            auth_mod._token = token
            auth_mod._token_expires_at = time.monotonic() + 3600
            with pytest.raises(UpstreamError, match="解密失败"):
                await auth_mod.auth_request(MagicMock(), "GET", "http://api", path)
