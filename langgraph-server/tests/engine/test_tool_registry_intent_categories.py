"""F5：intent_categories 运行时校验 + SYSTEM_TOOL_ALLOWLIST app 隔离 + strip。

适配真实 ToolDef / execute_tool 语义（与 plan 草稿的差异见 PR 报告）：
- ToolDef 用 `handler`（async (args, client) -> payload），非 `fn`。
- execute_tool 把 handler 返回包成 {"success": True, "data": <payload>}；
  失败返回 {"success": False, "error": <str>}。故断言走 r["data"] / r["error"]。
"""

import pytest

from engine.tool_registry import (
    TOOL_REGISTRY,
    ToolDef,
    execute_tool,
    register_system_caller,
    assert_allowlist_ready,
    assert_intent_coverage,
    SYSTEM_TOOL_ALLOWLIST,
)


@pytest.fixture
def fake_tool():
    async def _handler(args, client):
        # 回显 args，供 strip 断言；client 由 registry 注入（这里不用）
        return {"echo": args}

    TOOL_REGISTRY["fake.revenue"] = ToolDef(
        name="fake.revenue",
        description="fake",
        required_args=[],
        handler=_handler,
        retries=0,
        domain="fake",
        intent_categories=["revenue_query"],
    )
    yield "fake.revenue"
    TOOL_REGISTRY.pop("fake.revenue", None)


@pytest.mark.asyncio
async def test_intent_mismatch(fake_tool):
    r = await execute_tool(fake_tool, {}, intent="order_query", app="bot8p")
    assert r["success"] is False
    assert r["error"] == "tool_intent_mismatch"


@pytest.mark.asyncio
async def test_intent_in_categories(fake_tool):
    r = await execute_tool(fake_tool, {}, intent="revenue_query", app="bot8p")
    assert r["success"] is True


@pytest.mark.asyncio
async def test_system_caller_not_in_allowlist(fake_tool):
    # 系统直达（system_caller=True）未在 allowlist → 拦截
    r = await execute_tool(fake_tool, {}, system_caller=True, app="bot8p")
    assert r["success"] is False
    assert r["error"] == "system_tool_not_in_allowlist"


@pytest.mark.asyncio
async def test_system_caller_registered(fake_tool):
    register_system_caller("bot8p", fake_tool)
    r = await execute_tool(fake_tool, {}, system_caller=True, app="bot8p")
    assert r["success"] is True


@pytest.mark.asyncio
async def test_legacy_caller_passthrough(fake_tool):
    # intent=None 且非 system_caller → legacy/internal 调用，放行（不强制）。
    # 用显式 system_caller 区分系统直达，不再用 intent is None 推断，
    # 避免在 APP=bot8p 下误拦既有未传 intent 的普通工具调用。
    r = await execute_tool(fake_tool, {}, app="bot8p")
    assert r["success"] is True


@pytest.mark.asyncio
async def test_app_isolation(fake_tool):
    register_system_caller("moii", fake_tool)
    r = await execute_tool(fake_tool, {}, system_caller=True, app="bot8p")
    assert r["success"] is False
    assert r["error"] == "system_tool_not_in_allowlist", "moii 的 register 不应让 bot8p 通过"


@pytest.mark.asyncio
async def test_strip_server_fields(fake_tool):
    register_system_caller("bot8p", fake_tool)
    r = await execute_tool(fake_tool, {"store_id": "X", "other": 1}, system_caller=True, app="bot8p")
    assert r["success"] is True
    echoed = r["data"]["echo"]
    assert "store_id" not in echoed
    assert echoed["other"] == 1


@pytest.mark.asyncio
async def test_strip_skipped_for_unenforced_app(fake_tool):
    # 非 enforced app：不剥离服务端注入字段（仅 bot8p 防注入路径才 strip）
    r = await execute_tool(fake_tool, {"store_id": "X", "other": 1}, app="moii")
    assert r["success"] is True
    echoed = r["data"]["echo"]
    assert echoed["store_id"] == "X"
    assert echoed["other"] == 1


@pytest.mark.asyncio
async def test_unenforced_app_bypasses_guard(fake_tool):
    # moii 等未启用强制的 app：未注册也应放行（不被 allowlist 拦）
    r = await execute_tool(fake_tool, {}, system_caller=True, app="moii")
    assert r["success"]


@pytest.mark.asyncio
async def test_system_only_tool_rejected_on_intent_path():
    # system_only 工具禁止 LLM intent 路径直调
    async def _handler(args, client):
        return {"ok": True}

    TOOL_REGISTRY["fake.diag"] = ToolDef(
        name="fake.diag", description="diag", required_args=[],
        handler=_handler, retries=0, domain="fake", system_only=True,
    )
    try:
        r = await execute_tool("fake.diag", {}, intent="revenue_query", app="bot8p")
        assert r["success"] is False
        assert r["error"] == "tool_is_system_only"
    finally:
        TOOL_REGISTRY.pop("fake.diag", None)


def test_assert_allowlist_ready_missing():
    SYSTEM_TOOL_ALLOWLIST.clear()
    register_system_caller("bot8p", "manager.revenue")
    with pytest.raises(AssertionError, match="missing"):
        assert_allowlist_ready("bot8p", {"manager.revenue", "manager.overview"})


def test_assert_intent_coverage_flags_unconfigured():
    """P2-2：domain 下漏配 intent_categories 且非 system_only 的工具 → 启动断言失败。"""
    async def _h(args, client):
        return {}

    TOOL_REGISTRY["covtest.bad"] = ToolDef(
        name="covtest.bad", description="x", required_args=[],
        handler=_h, retries=0, domain="covtest",
    )
    TOOL_REGISTRY["covtest.ok"] = ToolDef(
        name="covtest.ok", description="x", required_args=[],
        handler=_h, retries=0, domain="covtest", intent_categories=["q"],
    )
    TOOL_REGISTRY["covtest.diag"] = ToolDef(
        name="covtest.diag", description="x", required_args=[],
        handler=_h, retries=0, domain="covtest", system_only=True,
    )
    try:
        with pytest.raises(AssertionError, match="covtest.bad"):
            assert_intent_coverage({"covtest"})
        # 移除漏配项后通过（system_only / 已配 intent 的不报）
        TOOL_REGISTRY.pop("covtest.bad")
        assert_intent_coverage({"covtest"})
    finally:
        for k in ("covtest.bad", "covtest.ok", "covtest.diag"):
            TOOL_REGISTRY.pop(k, None)
