"""API 健壮性：HTTP helper 分诊 + registry 重试/backoff 行为。

覆盖场景：
- 5xx / 429 / timeout / 连接错误 / JSON 坏 → UpstreamError（可重试）
- 4xx → BusinessError（不重试）
- Retry-After header 影响 backoff
- 副作用 POST（retries=0）不会重试
- 4xx 结果不污染缓存

不启真实上游：用 httpx.MockTransport 构造假服务端。
"""

from __future__ import annotations

import asyncio
from typing import Callable
from unittest.mock import patch

import httpx
import pytest

from engine import tool_registry as registry
from core.upstream_http import request_upstream
from engine.tool_registry import (
    BusinessError,
    ToolDef,
    UpstreamError,
    _compute_backoff,
    _parse_response_retry_after,
    execute_tool,
)


# ── Mock client helpers ────────────────────────────────────

def _make_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    """构造一个带 MockTransport 的 httpx 客户端，每次请求调 handler。"""
    transport = httpx.MockTransport(handler)
    return httpx.AsyncClient(transport=transport)


class CallCounter:
    def __init__(self, responder: Callable[[int], httpx.Response]):
        self.count = 0
        self.responder = responder

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.count += 1
        return self.responder(self.count)


# ── request_upstream：HTTP 分诊 ───────────────────────────

@pytest.mark.asyncio
async def test_request_upstream_5xx_raises_upstream():
    client = _make_client(lambda req: httpx.Response(503, text="down"))
    with pytest.raises(UpstreamError) as exc_info:
        await request_upstream(client, "GET", "http://fake", "/x")
    assert exc_info.value.status_code == 503
    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_request_upstream_429_carries_retry_after():
    client = _make_client(
        lambda req: httpx.Response(429, headers={"Retry-After": "2"}, text="slow down")
    )
    with pytest.raises(UpstreamError) as exc_info:
        await request_upstream(client, "GET", "http://fake", "/x")
    assert exc_info.value.status_code == 429
    assert exc_info.value.retry_after == 2.0


@pytest.mark.asyncio
async def test_request_upstream_4xx_raises_business():
    client = _make_client(lambda req: httpx.Response(404, text="not found"))
    with pytest.raises(BusinessError) as exc_info:
        await request_upstream(client, "GET", "http://fake", "/x")
    # 带 body 片段方便排查
    assert "404" in str(exc_info.value)
    assert "not found" in str(exc_info.value)


@pytest.mark.asyncio
async def test_request_upstream_timeout_becomes_upstream():
    def boom(req):
        raise httpx.ReadTimeout("timeout")
    client = _make_client(boom)
    with pytest.raises(UpstreamError) as exc_info:
        await request_upstream(client, "GET", "http://fake", "/x")
    assert exc_info.value.retryable is True


@pytest.mark.asyncio
async def test_request_upstream_connection_error_becomes_upstream():
    def boom(req):
        raise httpx.ConnectError("refused")
    client = _make_client(boom)
    with pytest.raises(UpstreamError):
        await request_upstream(client, "GET", "http://fake", "/x")


@pytest.mark.asyncio
async def test_request_upstream_bad_json_raises_upstream():
    client = _make_client(
        lambda req: httpx.Response(200, text="not-json-at-all", headers={"content-type": "text/html"})
    )
    with pytest.raises(UpstreamError):
        await request_upstream(client, "GET", "http://fake", "/x")


@pytest.mark.asyncio
async def test_request_upstream_ok_returns_dict():
    client = _make_client(
        lambda req: httpx.Response(200, json={"ok": True, "data": 42})
    )
    result = await request_upstream(client, "GET", "http://fake", "/x")
    assert result == {"ok": True, "data": 42}


# ── backoff 计算 ────────────────────────────────────────────

def test_compute_backoff_exponential():
    # base=0.3, attempt 0→0.3, 1→0.6, 2→1.2
    assert _compute_backoff(0, None) == pytest.approx(0.3)
    assert _compute_backoff(1, None) == pytest.approx(0.6)
    assert _compute_backoff(2, None) == pytest.approx(1.2)


def test_compute_backoff_respects_retry_after_when_larger():
    # 上游说等 1.0s，我们的指数是 0.3 → 用 1.0
    assert _compute_backoff(0, 1.0) == pytest.approx(1.0)


def test_compute_backoff_keeps_exp_when_retry_after_smaller():
    # 上游说 0.1s，指数是 0.6 → 用 0.6（避免打爆上游）
    assert _compute_backoff(1, 0.1) == pytest.approx(0.6)


def test_compute_backoff_capped():
    # 即使 retry_after 给出 60s，也不超过 RETRY_BACKOFF_MAX=3.0
    assert _compute_backoff(0, 60.0) == pytest.approx(registry.RETRY_BACKOFF_MAX)


def test_parse_response_retry_after_invalid():
    class _R:
        headers = {"Retry-After": "Fri, 01 Jan 2100 00:00:00 GMT"}
    # HTTP-date 格式暂不支持 → None
    assert _parse_response_retry_after(_R()) is None


# ── execute_tool：重试 / 幂等 / 缓存 ─────────────────────────

def _register_fake_tool(name: str, handler, retries: int = 1, required=None):
    registry.TOOL_REGISTRY[name] = ToolDef(
        name=name,
        description="fake",
        required_args=required or [],
        handler=handler,
        retries=retries,
        domain=name.split(".")[0] if "." in name else "",
    )
    # 这些测试走 execute_tool(intent=None, system_caller=False) 的 legacy/internal
    # 路径，bot8p 强制模式下放行（不需登记白名单），直接触达 handler 的重试/缓存语义。


@pytest.fixture(autouse=True)
def _cleanup_tool_state():
    registry._tool_cache.clear()
    yield
    registry._tool_cache.clear()
    for k in list(registry.TOOL_REGISTRY.keys()):
        if k.startswith("fake."):
            del registry.TOOL_REGISTRY[k]


@pytest.mark.asyncio
async def test_execute_tool_retries_on_upstream_then_succeeds():
    calls = {"n": 0}

    async def handler(args, client):
        calls["n"] += 1
        if calls["n"] < 2:
            raise UpstreamError("flaky", tool_name="fake.flaky")
        return {"ok": True}

    _register_fake_tool("fake.flaky", handler, retries=1)
    with patch("engine.tool_registry.get_client", return_value=_make_client(lambda r: httpx.Response(200, json={}))):
        result = await execute_tool("fake.flaky", {})
    assert result == {"success": True, "data": {"ok": True}}
    assert calls["n"] == 2


@pytest.mark.asyncio
async def test_execute_tool_business_error_never_retries():
    calls = {"n": 0}

    async def handler(args, client):
        calls["n"] += 1
        raise BusinessError("bad input", tool_name="fake.biz")

    _register_fake_tool("fake.biz", handler, retries=3)
    with patch("engine.tool_registry.get_client", return_value=_make_client(lambda r: httpx.Response(200, json={}))):
        result = await execute_tool("fake.biz", {})
    assert result == {"success": False, "error": "bad input"}
    assert calls["n"] == 1


@pytest.mark.asyncio
async def test_execute_tool_retries_zero_for_post():
    """retries=0 的工具：第一次上游错误就直接失败，不重试。"""
    calls = {"n": 0}

    async def handler(args, client):
        calls["n"] += 1
        raise UpstreamError("boom", tool_name="fake.post")

    _register_fake_tool("fake.post", handler, retries=0)
    with patch("engine.tool_registry.get_client", return_value=_make_client(lambda r: httpx.Response(200, json={}))):
        result = await execute_tool("fake.post", {})
    assert result["success"] is False
    assert calls["n"] == 1


@pytest.mark.asyncio
async def test_execute_tool_backoff_invoked():
    """UpstreamError 重试之间会 asyncio.sleep。"""
    async def handler(args, client):
        raise UpstreamError("x", tool_name="fake.slow")

    _register_fake_tool("fake.slow", handler, retries=1)
    sleeps: list[float] = []

    async def fake_sleep(d):
        sleeps.append(d)

    with patch("engine.tool_registry.get_client", return_value=_make_client(lambda r: httpx.Response(200, json={}))), \
         patch("asyncio.sleep", side_effect=fake_sleep):
        await execute_tool("fake.slow", {})
    # retries=1 → 2 次尝试 → 1 次 backoff
    assert sleeps == [pytest.approx(0.3)]


@pytest.mark.asyncio
async def test_execute_tool_timeout_goes_through_retry():
    """httpx.TimeoutException 兜底路径也会重试 + backoff。"""
    calls = {"n": 0}

    async def handler(args, client):
        calls["n"] += 1
        if calls["n"] < 2:
            raise httpx.ReadTimeout("t")
        return {"ok": True}

    _register_fake_tool("fake.timeout", handler, retries=1)
    with patch("engine.tool_registry.get_client", return_value=_make_client(lambda r: httpx.Response(200, json={}))), \
         patch("asyncio.sleep", return_value=None):
        result = await execute_tool("fake.timeout", {})
    assert result["success"] is True
    assert calls["n"] == 2


@pytest.mark.asyncio
async def test_execute_tool_4xx_business_not_cached():
    """即便工具在 IDEMPOTENT_TOOLS 里，4xx 失败也不应写入缓存。"""
    calls = {"n": 0}

    async def handler(args, client):
        calls["n"] += 1
        raise BusinessError("404 upstream", tool_name="fake.cachable")

    _register_fake_tool("fake.cachable", handler, retries=0)
    # 加入 IDEMPOTENT_TOOLS 验证缓存路径
    registry.IDEMPOTENT_TOOLS.add("fake.cachable")
    try:
        with patch("engine.tool_registry.get_client", return_value=_make_client(lambda r: httpx.Response(200, json={}))):
            r1 = await execute_tool("fake.cachable", {"a": 1})
            r2 = await execute_tool("fake.cachable", {"a": 1})
        assert r1["success"] is False
        assert r2["success"] is False
        # 第二次不应命中缓存，handler 要被再次调用
        assert calls["n"] == 2
    finally:
        registry.IDEMPOTENT_TOOLS.discard("fake.cachable")
