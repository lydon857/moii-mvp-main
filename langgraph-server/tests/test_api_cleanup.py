"""API cleanup：纯函数单测。

覆盖：
- MCP TOOLS schema 共享
- rate-limit 桶分类
- token 选择
- api_metrics fallback 计数

运行：cd langgraph-server && python -m pytest tests/test_api_cleanup.py -v
"""

from __future__ import annotations

import pytest


# ── #1 MCP schema 统一 ────────────────────────────────────

def test_mcp_tools_schema_shared():
    """SSE 和 REST 两套路由引用同一份 TOOLS"""
    from apps.moii.mcp_tools_schema import MCP_TOOLS, MULTI_AGENT_RUN_TOOL, SMART_ROUTE_TOOL
    names = {t["name"] for t in MCP_TOOLS}
    assert names == {"multi_agent_run", "smart_route"}
    # multi_agent_run 必须声明 paper_id/machine_id/site_id/user_memory
    props = MULTI_AGENT_RUN_TOOL["inputSchema"]["properties"]
    for k in ("query", "paper_id", "machine_id", "site_id", "user_memory"):
        assert k in props, f"missing {k} in multi_agent_run schema"


# ── #2 api_metrics 内存计数器 ─────────────────────────────

def test_api_metrics_counter():
    import apps.moii.api_metrics as api_metrics
    api_metrics._fallback_counts.clear()
    api_metrics.inc_missing_site_id("chat_messages")
    api_metrics.inc_missing_site_id("chat_messages")
    api_metrics.inc_deprecated_hit("agent_chat")
    snap = api_metrics.snapshot()
    assert snap["missing_site_id:chat_messages"] == 2
    assert snap["deprecated_hit:agent_chat"] == 1


# ── #6/#7 rate-limit 桶 + token 选择 ──────────────────────

def test_classify_bucket():
    from apps.moii.api_routing import classify_bucket
    kw = dict(
        chat=30, admin=120, mcp=60,
        stt=20, tts=60, livekit=3, audio=20, default=30,
    )
    assert classify_bucket("/admin/unresolved", **kw) == ("admin", 120)
    assert classify_bucket("/admin/unresolved/bulk_resolve", **kw) == ("admin", 120)
    assert classify_bucket("/mcp/tools", **kw) == ("mcp", 60)
    assert classify_bucket("/sse", **kw) == ("mcp", 60)
    assert classify_bucket("/messages", **kw) == ("mcp", 60)
    # W5 S3 — STT / TTS / LiveKit 独立桶
    assert classify_bucket("/v1/audio/transcribe", **kw) == ("stt", 20)
    assert classify_bucket("/v1/audio/synthesize", **kw) == ("tts", 60)
    assert classify_bucket("/v1/livekit/token", **kw) == ("livekit", 3)
    assert classify_bucket("/v1/audio/future-endpoint", **kw) == ("audio", 20)  # 兜底桶
    assert classify_bucket("/v1/chat-messages", **kw) == ("chat", 30)
    assert classify_bucket("/v1/agent/chat", **kw) == ("chat", 30)
    assert classify_bucket("/v1/conversation/abc/flush", **kw) == ("chat", 30)
    assert classify_bucket("/v1/session/1/history", **kw) == ("chat", 30)
    assert classify_bucket("/v1/room/abc/ack", **kw) == ("chat", 30)
    assert classify_bucket("/foo", **kw) == ("default", 30)


def test_select_token_with_independent_tokens():
    from apps.moii.api_routing import select_token
    kw = dict(default_token="d", admin_token="a", mcp_token="m")
    assert select_token("/admin/unresolved", **kw) == "a"
    assert select_token("/admin/graph", **kw) == "a"
    assert select_token("/admin/metrics", **kw) == "a"
    assert select_token("/mcp/tools", **kw) == "m"
    assert select_token("/sse", **kw) == "m"
    assert select_token("/messages", **kw) == "m"
    assert select_token("/v1/chat-messages", **kw) == "d"
    assert select_token("/v1/conversation/abc/flush", **kw) == "d"


def test_select_token_fallback_all_same():
    """未配置独立 token 时，main.py 会把 admin/mcp 设为同一个 default。"""
    from apps.moii.api_routing import select_token
    kw = dict(default_token="main", admin_token="main", mcp_token="main")
    assert select_token("/admin/x", **kw) == "main"
    assert select_token("/mcp/tools", **kw) == "main"
    assert select_token("/v1/chat-messages", **kw) == "main"
