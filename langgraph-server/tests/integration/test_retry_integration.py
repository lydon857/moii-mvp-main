"""场景 4：重试/退避/超时集成测试。

验证：
- 5xx 自动重试
- 429 + Retry-After 解析
- 4xx 不重试
- 超时处理
- 指数退避计算
"""

from __future__ import annotations

import httpx
import pytest


async def test_5xx_auto_retry():
    """工具 handler 第一次抛 UpstreamError（5xx），第二次成功。"""
    from engine.tool_registry import (
        TOOL_REGISTRY, ToolDef, execute_tool, UpstreamError,
    )

    call_count = 0

    async def _handler(args, client):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise UpstreamError("上游 500", tool_name="test.tool", status_code=500)
        return {"ok": True}

    tool = ToolDef(
        name="test.retry_5xx", description="test", required_args=[],
        handler=_handler, retries=1,
    )
    TOOL_REGISTRY["test.retry_5xx"] = tool
    try:
        result = await execute_tool("test.retry_5xx", {})
        assert result["success"] is True
        assert result["data"]["ok"] is True
        assert call_count == 2
    finally:
        del TOOL_REGISTRY["test.retry_5xx"]


async def test_429_retry_after():
    """429 响应带 Retry-After → UpstreamError 携带 retry_after 值。"""
    from engine.tool_registry import (
        TOOL_REGISTRY, ToolDef, execute_tool, UpstreamError,
    )

    async def _handler(args, client):
        raise UpstreamError(
            "限流", tool_name="test.tool", status_code=429, retry_after=2.0,
        )

    tool = ToolDef(
        name="test.retry_429", description="test", required_args=[],
        handler=_handler, retries=0,
    )
    TOOL_REGISTRY["test.retry_429"] = tool
    try:
        result = await execute_tool("test.retry_429", {})
        assert result["success"] is False
        assert "限流" in result["error"] or "上游不可用" in result["error"]
    finally:
        del TOOL_REGISTRY["test.retry_429"]


async def test_4xx_no_retry():
    """BusinessError（4xx）不重试，只请求一次。"""
    from engine.tool_registry import (
        TOOL_REGISTRY, ToolDef, execute_tool, BusinessError,
    )

    call_count = 0

    async def _handler(args, client):
        nonlocal call_count
        call_count += 1
        raise BusinessError("参数错误", tool_name="test.tool", status_code=400)

    tool = ToolDef(
        name="test.no_retry_4xx", description="test", required_args=[],
        handler=_handler, retries=1,
    )
    TOOL_REGISTRY["test.no_retry_4xx"] = tool
    try:
        result = await execute_tool("test.no_retry_4xx", {})
        assert result["success"] is False
        assert "参数错误" in result["error"]
        assert call_count == 1
    finally:
        del TOOL_REGISTRY["test.no_retry_4xx"]


async def test_timeout_triggers_retry():
    """httpx.TimeoutException → 重试。"""
    from engine.tool_registry import (
        TOOL_REGISTRY, ToolDef, execute_tool,
    )

    call_count = 0

    async def _handler(args, client):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise httpx.TimeoutException("连接超时")
        return {"recovered": True}

    tool = ToolDef(
        name="test.timeout_retry", description="test", required_args=[],
        handler=_handler, retries=1,
    )
    TOOL_REGISTRY["test.timeout_retry"] = tool
    try:
        result = await execute_tool("test.timeout_retry", {})
        assert result["success"] is True
        assert call_count == 2
    finally:
        del TOOL_REGISTRY["test.timeout_retry"]


def test_compute_backoff_values():
    """验证 _compute_backoff 各级值 + 上限 3.0s。"""
    from engine.tool_registry import _compute_backoff

    assert _compute_backoff(0, None) == pytest.approx(0.3)
    assert _compute_backoff(1, None) == pytest.approx(0.6)
    assert _compute_backoff(2, None) == pytest.approx(1.2)
    assert _compute_backoff(3, None) == pytest.approx(2.4)
    assert _compute_backoff(4, None) == pytest.approx(3.0)
    assert _compute_backoff(10, None) == pytest.approx(3.0)

    assert _compute_backoff(0, 2.0) == pytest.approx(2.0)
    assert _compute_backoff(0, 5.0) == pytest.approx(3.0)
