"""平台同步：签名协议与禁用态单测。

运行：
    cd langgraph-server
    python -m pytest tests/test_platform_sync.py -v
"""

from __future__ import annotations

import hashlib
import hmac
from unittest.mock import patch

import pytest

from apps.moii.platform_sync.client import PlatformSyncClient, sign_request


# ── 签名纯函数 ─────────────────────────────────────────

def test_sign_request_matches_manual_hmac():
    site = "store_A"
    ts = 1_700_000_000_000
    body = b'{"items":[{"id":1}],"batch_id":"x","schema_version":1}'
    key = "secret-key-0"

    expected_body_sha = hashlib.sha256(body).hexdigest()
    expected_msg = f"{site}\n{ts}\n{expected_body_sha}".encode()
    expected_sig = hmac.new(key.encode(), expected_msg, hashlib.sha256).hexdigest()

    assert sign_request(site, ts, body, key) == expected_sig


def test_sign_request_changes_when_any_field_changes():
    base = sign_request("store_A", 1, b"body", "k")
    # site 变
    assert sign_request("store_B", 1, b"body", "k") != base
    # ts 变
    assert sign_request("store_A", 2, b"body", "k") != base
    # body 变
    assert sign_request("store_A", 1, b"body!", "k") != base
    # key 变
    assert sign_request("store_A", 1, b"body", "k2") != base


# ── client.enabled / post_batch 禁用态 ─────────────────

@pytest.mark.asyncio
async def test_post_batch_skips_when_disabled():
    """PLATFORM_SYNC_ENABLED=false 时直接 skip，不访问网络"""
    with patch("apps.moii.platform_sync.client.PLATFORM_SYNC_ENABLED", False):
        client = PlatformSyncClient(url="https://p.example/", sign_key="k")
        result = await client.post_batch("unresolved", "store_A", [{"id": 1}])
    assert result == {"skipped": True, "reason": "disabled"}


@pytest.mark.asyncio
async def test_post_batch_skips_when_url_empty():
    """启用但 URL 为空也 skip"""
    with patch("apps.moii.platform_sync.client.PLATFORM_SYNC_ENABLED", True):
        client = PlatformSyncClient(url="", sign_key="k")
        result = await client.post_batch("unresolved", "store_A", [{"id": 1}])
    assert result == {"skipped": True, "reason": "disabled"}


@pytest.mark.asyncio
async def test_post_batch_skips_when_no_site_id():
    with patch("apps.moii.platform_sync.client.PLATFORM_SYNC_ENABLED", True):
        client = PlatformSyncClient(url="https://p.example/", sign_key="k")
        result = await client.post_batch("unresolved", "", [{"id": 1}])
    assert result == {"skipped": True, "reason": "no_site_id"}
