"""bot8p.main 单元测试。"""

from __future__ import annotations

import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from apps.bot8p.main import app, _sse_event, _rate_counters


# ── _sse_event 纯函数测试 ───────────────────────────────────


class TestSseEvent:
    def test_format(self):
        result = _sse_event("token", {"token": "你"})
        assert result == b'event: token\ndata: {"token": "\xe4\xbd\xa0"}\n\n'

    def test_intent_event(self):
        result = _sse_event("intent", {"intent": "revenue_query", "confidence": 0.95})
        text = result.decode("utf-8")
        assert text.startswith("event: intent\n")
        assert "revenue_query" in text

    def test_done_event(self):
        result = _sse_event("done", {"latency_ms": 120, "session_id": "abc"})
        text = result.decode("utf-8")
        assert "event: done\n" in text
        assert "120" in text

    def test_special_chars_escaped(self):
        result = _sse_event("token", {"token": "a\nb"})
        text = result.decode("utf-8")
        assert "\\n" in text  # JSON escaped


# ── 健康检查端点 ────────────────────────────────────────────


class TestHealthEndpoint:
    @pytest.mark.asyncio
    async def test_health_returns_ok(self):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/health")
        assert resp.status_code != 401  # OPTIONS skips auth
        data = resp.json()
        assert data["status"] == "ok"
        assert data["app"] == "langgraph-bot8p"


# ── 认证中间件测试 ─────────────────────────────────────────


class TestAuthMiddleware:
    @pytest.mark.asyncio
    async def test_no_token_returns_401(self):
        with patch("apps.bot8p.main.BOT8P_API_TOKEN", "secret-token"):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/chat", json={"query": "你好"})
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_wrong_token_returns_401(self):
        with patch("apps.bot8p.main.BOT8P_API_TOKEN", "secret-token"):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat",
                    json={"query": "你好"},
                    headers={"Authorization": "Bearer wrong-token"},
                )
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_valid_token_passes_auth(self):
        """有效 token 不返回 401（可能返回其他业务错误）。"""
        with patch("apps.bot8p.main.BOT8P_API_TOKEN", "secret-token"):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat",
                    json={"query": "你好"},
                    headers={"Authorization": "Bearer secret-token"},
                )
        assert resp.status_code != 401

    @pytest.mark.asyncio
    async def test_health_skips_auth(self):
        """/health 不需要认证。"""
        with patch("apps.bot8p.main.BOT8P_API_TOKEN", "secret-token"):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.get("/health")
        assert resp.status_code != 401  # OPTIONS skips auth

    @pytest.mark.asyncio
    async def test_options_skips_auth(self):
        """OPTIONS 请求跳过认证。"""
        with patch("apps.bot8p.main.BOT8P_API_TOKEN", "secret-token"):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.options("/api/chat")
        assert resp.status_code != 401  # OPTIONS skips auth


# ── 速率限制测试 ────────────────────────────────────────────


class TestRateLimit:
    @pytest.mark.asyncio
    async def test_rate_limit_exceeded(self):
        """超过速率限制返回 429。"""
        _rate_counters.clear()
        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main.RATE_LIMIT_CHAT", 2),
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 前 2 次应该通过
                for _ in range(2):
                    await client.post("/api/chat", json={"query": "test"})
                # 第 3 次应被限流
                resp = await client.post("/api/chat", json={"query": "test"})
        assert resp.status_code == 429
        assert "频繁" in resp.json()["error"]
        _rate_counters.clear()

    @pytest.mark.asyncio
    async def test_rate_limit_different_ips(self):
        """不同 IP 独立计数（PR-3.3 起 X-Real-IP 仅当来自可信代理才认；
        测试通过 mock _is_trusted_peer 全部返回 True 模拟内网部署）。"""
        _rate_counters.clear()
        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main.RATE_LIMIT_CHAT", 1),
            patch("apps.bot8p.main._is_trusted_peer", return_value=True),
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # IP 1
                await client.post(
                    "/api/chat",
                    json={"query": "test"},
                    headers={"X-Real-IP": "10.0.0.1"},
                )
                # IP 2 应该不受 IP 1 的限制
                resp = await client.post(
                    "/api/chat",
                    json={"query": "test"},
                    headers={"X-Real-IP": "10.0.0.2"},
                )
        assert resp.status_code != 429
        _rate_counters.clear()


# ── /api/chat 端点测试 ──────────────────────────────────────


class TestApiChat:
    @pytest.mark.asyncio
    async def test_fast_path_hit(self):
        """fast_path 命中直接返回。"""
        from apps.bot8p.fast_path import FastPathHit

        fake_hit = FastPathHit(
            intent="shift_report",
            reply="当班营收100元",
            tool_name="manager.shift",
            args={},
            result={"success": True},
            latency_ms=50,
        )
        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=fake_hit),
            patch("apps.bot8p.main._audit.schedule_audit"),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/chat", json={"query": "交班"})

        assert resp.status_code != 401  # OPTIONS skips auth
        data = resp.json()
        assert data["reply"] == "当班营收100元"
        assert data["intent"] == "shift_report"
        assert "manager.shift" in data["tool_calls"]

    @pytest.mark.asyncio
    async def test_graph_timeout_returns_friendly_message(self):
        """graph 超时返回友好提示。"""
        import httpx as httpx_mod

        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
        ):
            mock_graph.ainvoke = AsyncMock(side_effect=httpx_mod.TimeoutException("timeout", request=httpx_mod.Request("GET", "http://test")))
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/chat", json={"query": "查数据"})

        assert resp.status_code != 401  # OPTIONS skips auth
        assert "超时" in resp.json()["reply"] or "再说一次" in resp.json()["reply"]

    @pytest.mark.asyncio
    async def test_upstream_error_returns_friendly_message(self):
        """上游错误返回友好提示。"""
        from engine.tool_registry import UpstreamError

        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
        ):
            mock_graph.ainvoke = AsyncMock(side_effect=UpstreamError("service down"))
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/chat", json={"query": "查数据"})

        assert resp.status_code != 401  # OPTIONS skips auth
        assert "不稳" in resp.json()["reply"]

    @pytest.mark.asyncio
    async def test_business_error_returns_message(self):
        """业务错误返回错误信息。"""
        from engine.tool_registry import BusinessError

        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
        ):
            mock_graph.ainvoke = AsyncMock(side_effect=BusinessError("site_id 未配置", tool_name="test"))
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/chat", json={"query": "查数据"})

        assert resp.status_code != 401  # OPTIONS skips auth
        assert "未配置" in resp.json()["reply"]

    @pytest.mark.asyncio
    async def test_all_tools_failed_site_id_error(self):
        """全部工具失败且错误含 site_id → 部署配置提示。"""
        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
            patch("apps.bot8p.main._audit.schedule_audit"),
        ):
            mock_graph.ainvoke = AsyncMock(return_value={
                "intent": "revenue_query",
                "response": "这是幻觉",
                "agent_results": [{
                    "result": {
                        "tool_calls": [{
                            "tool": "manager.revenue",
                            "args": {},
                            "result": {"success": False, "error": "site_id 未配置"},
                        }]
                    }
                }],
            })
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/chat", json={"query": "查营收"})

        assert resp.status_code != 401  # OPTIONS skips auth
        assert "部署配置" in resp.json()["reply"]

    @pytest.mark.asyncio
    async def test_all_tools_failed_timeout(self):
        """全部工具失败且错误含超时 → 超时提示。"""
        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
            patch("apps.bot8p.main._audit.schedule_audit"),
        ):
            mock_graph.ainvoke = AsyncMock(return_value={
                "intent": "revenue_query",
                "response": "",
                "agent_results": [{
                    "result": {
                        "tool_calls": [{
                            "tool": "manager.revenue",
                            "args": {},
                            "result": {"success": False, "error": "请求超时"},
                        }]
                    }
                }],
            })
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/chat", json={"query": "查营收"})

        assert resp.status_code != 401  # OPTIONS skips auth
        assert "超时" in resp.json()["reply"]


# ── lifespan 启动/关闭测试 ─────────────────────────────────


class TestLifespan:
    # F5：lifespan 自身显式调 register_fast_path_system_callers() 再断言就绪，
    # 不再依赖 import 副作用或测试预登记白名单。

    @pytest.mark.asyncio
    async def test_startup_calls_subsystems(self):
        """lifespan 启动时依次调用 register_router、preload_skills、load_intent_cache、get_pool。"""
        # preload_skills 和 close_client 是 main.py 顶层 import，必须 patch 在消费者模块
        with (
            patch("engine.nodes.router.register_app_router_config") as mock_reg,
            patch("apps.bot8p.main.preload_skills") as mock_preload,
            patch("engine.intent_cache.load_from_redis", new_callable=AsyncMock) as mock_load_cache,
            patch("core.db_pool.get_pool", new_callable=AsyncMock) as mock_get_pool,
            patch("core.tracing.flush", new_callable=AsyncMock),
            patch("apps.bot8p.main.close_client", new_callable=AsyncMock),
            patch("core.db_pool.close_pool", new_callable=AsyncMock),
            patch("core.redis_client.close_redis", new_callable=AsyncMock),
        ):
            from apps.bot8p.main import app as lifespan_app
            async with lifespan_app.router.lifespan_context(lifespan_app):
                pass
            mock_reg.assert_called_once()
            mock_preload.assert_called_once()
            mock_load_cache.assert_awaited_once()
            mock_get_pool.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_shutdown_flushes_and_closes(self):
        """lifespan 退出时依次 flush_tracing、close_client、close_pool、close_redis。"""
        with (
            patch("engine.nodes.router.register_app_router_config"),
            patch("apps.bot8p.main.preload_skills"),
            patch("engine.intent_cache.load_from_redis", new_callable=AsyncMock),
            patch("core.db_pool.get_pool", new_callable=AsyncMock),
            patch("core.tracing.flush", new_callable=AsyncMock) as mock_flush,
            patch("apps.bot8p.main.close_client", new_callable=AsyncMock) as mock_close_client,
            patch("core.db_pool.close_pool", new_callable=AsyncMock) as mock_close_pool,
            patch("core.redis_client.close_redis", new_callable=AsyncMock) as mock_close_redis,
        ):
            from apps.bot8p.main import app as lifespan_app
            async with lifespan_app.router.lifespan_context(lifespan_app):
                pass
            mock_flush.assert_awaited_once()
            mock_close_client.assert_awaited_once()
            mock_close_pool.assert_awaited_once()
            mock_close_redis.assert_awaited_once()


# ── /api/chat/stream SSE 端点测试 ───────────────────────────


class TestApiChatStream:
    @pytest.mark.asyncio
    async def test_sse_fast_path_events(self):
        """fast_path 命中时 SSE 事件序列：intent → tool_call_start → tool_call_result → token... → done。"""
        from apps.bot8p.fast_path import FastPathHit

        fake_hit = FastPathHit(
            intent="shift_report",
            reply="好",
            tool_name="manager.shift",
            args={},
            # 模拟真实上游信封 {code, msg, data}
            result={"code": 200, "msg": "success", "data": {"shift_count": 1, "operator": "测试员"}},
            latency_ms=30,
        )
        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=fake_hit),
            patch("apps.bot8p.main._audit.schedule_audit"),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat/stream",
                    json={"query": "交班"},
                    headers={"Authorization": "Bearer "},
                )

        assert resp.status_code != 401  # OPTIONS skips auth
        text = resp.text
        assert "event: intent\n" in text
        assert "event: tool_call_start\n" in text
        assert "event: tool_call_result\n" in text
        assert "event: token\n" in text
        assert "event: done\n" in text
        # tool_call_result 必须携带上游真实 data，供前端 widget 渲染
        assert '"data"' in text
        assert "shift_count" in text
        assert "测试员" in text

    @pytest.mark.asyncio
    async def test_sse_error_handling(self):
        """graph 超时时 SSE 输出 error intent + token + done。"""
        import httpx as httpx_mod

        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
        ):
            mock_graph.ainvoke = AsyncMock(side_effect=httpx_mod.TimeoutException("timeout", request=httpx_mod.Request("GET", "http://test")))
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat/stream",
                    json={"query": "查数据"},
                    headers={"Authorization": "Bearer "},
                )

        assert resp.status_code != 401  # OPTIONS skips auth
        text = resp.text
        assert "event: intent\n" in text
        assert '"error"' in text or "timeout" in text
        assert "event: done\n" in text

    @pytest.mark.asyncio
    async def test_sse_graph_success_with_tools(self):
        """graph 正常返回时 SSE 事件序列：intent → tool_call_start/result → token → done。"""
        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
            patch("apps.bot8p.main._audit.schedule_audit"),
        ):
            mock_graph.ainvoke = AsyncMock(return_value={
                "intent": "revenue_query",
                "confidence": 0.9,
                "response": "今天营收500元",
                "agent_results": [{
                    "result": {
                        "tool_calls": [{
                            "tool": "manager.revenue",
                            "args": {"range_type": "today"},
                            "result": {"success": True, "data": {"sales": 500}},
                        }]
                    }
                }],
            })
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat/stream",
                    json={"query": "今天营收"},
                    headers={"Authorization": "Bearer "},
                )

        assert resp.status_code != 401
        text = resp.text
        assert "event: intent\n" in text
        assert "revenue_query" in text
        assert "event: tool_call_start\n" in text
        assert "event: tool_call_result\n" in text
        assert "event: token\n" in text
        assert "event: done\n" in text
        # graph 路径下 tool_call_result 也必须把 result.data 推出去
        assert '"data"' in text
        assert "sales" in text  # data: {"sales": 500} 应被序列化进事件

    @pytest.mark.asyncio
    async def test_sse_graph_success_empty_response_fallback(self):
        """response 为空时从 agent_results 取 answer 作为 token 输出。"""
        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
            patch("apps.bot8p.main._audit.schedule_audit"),
        ):
            mock_graph.ainvoke = AsyncMock(return_value={
                "intent": "revenue_query",
                "confidence": 0.8,
                "response": "",
                "agent_results": [{
                    "result": {
                        "answer": "兜底回复内容",
                        "tool_calls": [],
                    }
                }],
            })
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat/stream",
                    json={"query": "查营收"},
                    headers={"Authorization": "Bearer "},
                )

        assert resp.status_code != 401
        text = resp.text
        # SSE 逐字发送，检查关键字符存在
        assert "兜" in text
        assert "底" in text
        assert "event: done\n" in text

    @pytest.mark.asyncio
    async def test_sse_generic_exception(self):
        """graph 抛 RuntimeError 时 SSE 输出 error intent + 友好提示。"""
        with (
            patch("apps.bot8p.main.BOT8P_API_TOKEN", ""),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
        ):
            mock_graph.ainvoke = AsyncMock(side_effect=RuntimeError("unexpected error"))
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat/stream",
                    json={"query": "查数据"},
                    headers={"Authorization": "Bearer "},
                )

        assert resp.status_code != 401
        text = resp.text
        assert "event: intent\n" in text
        assert "event: done\n" in text
