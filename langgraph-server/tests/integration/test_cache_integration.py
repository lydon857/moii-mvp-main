"""场景 7：缓存一致性集成测试。

验证：
- 幂等工具缓存命中（handler 只被调用一次）
- 写操作后缓存失效
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest


async def test_idempotent_tool_cache_hit():
    """幂等工具第二次调用返回缓存，handler 只执行一次。"""
    from engine.tool_registry import (
        TOOL_REGISTRY, ToolDef, execute_tool, invalidate_tool_cache,
    )

    call_count = 0

    async def _handler(args, client):
        nonlocal call_count
        call_count += 1
        return {"items": [1, 2, 3]}

    # 注册为幂等工具
    from engine.tool_registry import IDEMPOTENT_TOOLS
    tool_name = "food.categories"
    original_in_registry = tool_name in TOOL_REGISTRY

    tool = ToolDef(
        name=tool_name, description="test", required_args=[],
        handler=_handler, retries=0,
    )
    TOOL_REGISTRY[tool_name] = tool
    was_idempotent = tool_name in IDEMPOTENT_TOOLS
    IDEMPOTENT_TOOLS.add(tool_name)
    try:
        # 第一次调用
        result1 = await execute_tool(tool_name, {})
        assert result1["success"] is True
        assert call_count == 1

        # 第二次调用 — 应返回缓存
        result2 = await execute_tool(tool_name, {})
        assert result2["success"] is True
        assert call_count == 1  # handler 没有被再次调用

        # 失效缓存
        invalidate_tool_cache(tool_name)

        # 第三次调用 — 重新执行
        result3 = await execute_tool(tool_name, {})
        assert result3["success"] is True
        assert call_count == 2  # handler 被再次调用
    finally:
        if not original_in_registry:
            del TOOL_REGISTRY[tool_name]
        if not was_idempotent:
            IDEMPOTENT_TOOLS.discard(tool_name)


async def test_write_operation_invalidates_cache():
    """写操作成功后 invalidate_tool_cache 清除相关幂等工具缓存。"""
    from engine.tool_registry import (
        _set_cache, _get_cached, _cache_key, invalidate_tool_cache,
    )

    # 模拟缓存 order.list 结果
    args = {"limit": 10}
    key = _cache_key("order.list", args)
    _set_cache(key, {"success": True, "data": [{"id": 1}]}, ttl=60, tool_name="order.list")

    # 缓存存在
    cached = _get_cached(key)
    assert cached is not None

    # 写操作后失效
    removed = invalidate_tool_cache("order.list")
    assert removed >= 1

    # 缓存已清除
    cached = _get_cached(key)
    assert cached is None
