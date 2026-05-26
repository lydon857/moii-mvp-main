"""bot8p.main 单元测试。"""

from __future__ import annotations

import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from apps.bot8p.main import app, _sse_event, _rate_counters
from apps.bot8p.auth_operator import OperatorScope

# M1-T1：共享 BOT8P_API_TOKEN 已被 per-operator 鉴权取代。测试通过 patch
# apps.bot8p.main.resolve_operator 注入一个固定 operator 来通过中间件鉴权。
# store_ids 含 "site-001"，与各测试里 patch 的 UPSTREAM_AUTH_USERNAME 对齐（过 D2）。
_TEST_SCOPE = OperatorScope("op-test", ("site-001",), "manager")


class _StubScheduler:
    """lifespan 测试替身：记录 start/stop 是否被 await，不启动任何真实后台 tick。"""

    def __init__(self) -> None:
        self.started = False
        self.stopped = False

    async def start(self) -> None:
        self.started = True

    async def stop(self, timeout_s: float = 10.0) -> None:
        self.stopped = True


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
    async def test_missing_credentials_returns_401(self):
        """无 Authorization / X-Operator-Id → resolve_operator 返回 None → 401。"""
        with patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=None)):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post("/api/chat", json={"query": "你好"})
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_invalid_operator_returns_401(self):
        """token / operator_id 无效 → resolve_operator 返回 None → 401。"""
        with patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=None)):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat",
                    json={"query": "你好"},
                    headers={"Authorization": "Bearer wrong-token", "X-Operator-Id": "op-x"},
                )
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_valid_operator_passes_auth(self):
        """有效 operator 不返回 401（可能返回其他业务错误）。"""
        with (
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph"),
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat",
                    json={"query": "你好"},
                    headers={"Authorization": "Bearer ok", "X-Operator-Id": "op-test"},
                )
        assert resp.status_code != 401

    @pytest.mark.asyncio
    async def test_store_mismatch_returns_403(self):
        """中间件：query 带 store_id 且不在 operator 授权门店 → 403。"""
        with patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat?store_id=other-store",
                    json={"query": "你好"},
                    headers={"Authorization": "Bearer ok", "X-Operator-Id": "op-test"},
                )
        assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_health_skips_auth(self):
        """/health 不需要认证。"""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/health")
        assert resp.status_code != 401

    @pytest.mark.asyncio
    async def test_options_skips_auth(self):
        """OPTIONS 请求跳过认证。"""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.options("/api/chat")
        assert resp.status_code != 401  # OPTIONS skips auth

    @pytest.mark.asyncio
    async def test_cors_preflight_allows_operator_id_header(self):
        """真实浏览器 preflight：带 X-Operator-Id 的跨域请求必须通过。

        per-operator 鉴权要求请求带 X-Operator-Id，CORS allow_headers 不放行则
        preflight 被 CORSMiddleware 判为 disallowed header（400），店长端入口不可用。
        """
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.options(
                "/api/chat",
                headers={
                    "Origin": "http://localhost:3001",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "authorization,x-operator-id,content-type",
                },
            )
        # 任一被请求头不在 allow_headers → CORSMiddleware 返回 400 "Disallowed CORS headers"
        assert resp.status_code == 200
        allowed = resp.headers.get("access-control-allow-headers", "").lower()
        assert "x-operator-id" in allowed


# ── 速率限制测试 ────────────────────────────────────────────


class TestRateLimit:
    @pytest.mark.asyncio
    async def test_rate_limit_exceeded(self):
        """同一 operator 超过速率限制返回 429（限流 key = operator_id）。"""
        from apps.bot8p.fast_path import FastPathHit

        _rate_counters.clear()
        hit = FastPathHit(intent="chitchat", reply="ok", tool_name="t",
                          args={}, result={"success": True}, latency_ms=1)
        with (
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
            patch("apps.bot8p.main.RATE_LIMIT_CHAT", 2),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=hit),
            patch("apps.bot8p.main._audit.schedule_audit"),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
        ):
            hdr = {"Authorization": "Bearer ok", "X-Operator-Id": "op-test"}
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 前 2 次应该通过
                for _ in range(2):
                    await client.post("/api/chat", json={"query": "test"}, headers=hdr)
                # 第 3 次应被限流
                resp = await client.post("/api/chat", json={"query": "test"}, headers=hdr)
        assert resp.status_code == 429
        assert "频繁" in resp.json()["error"]
        _rate_counters.clear()

    @pytest.mark.asyncio
    async def test_rate_limit_different_operators(self):
        """不同 operator 独立计数（限流 key 改为 operator_id 后的等价回归）。"""
        from apps.bot8p.fast_path import FastPathHit

        _rate_counters.clear()
        hit = FastPathHit(intent="chitchat", reply="ok", tool_name="t",
                          args={}, result={"success": True}, latency_ms=1)

        async def _resolve(token, operator_id):
            # 按请求头的 operator_id 造 scope，使不同 operator 落到不同限流桶
            return OperatorScope(operator_id or "anon", ("site-001",), "manager")

        with (
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(side_effect=_resolve)),
            patch("apps.bot8p.main.RATE_LIMIT_CHAT", 1),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=hit),
            patch("apps.bot8p.main._audit.schedule_audit"),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
        ):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # operator A 用满配额
                await client.post(
                    "/api/chat", json={"query": "test"},
                    headers={"Authorization": "Bearer a", "X-Operator-Id": "op-A"},
                )
                # operator B 不受 A 的限制
                resp = await client.post(
                    "/api/chat", json={"query": "test"},
                    headers={"Authorization": "Bearer b", "X-Operator-Id": "op-B"},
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
    async def test_sticky_clarify_persists_across_two_rounds(self):
        """[J6] 同 session_id 两轮请求：第一轮 clarify 后，第二轮初始 state 恢复
        上一轮业务 last_intent + clarify_pending（证明 load/save_session 真正接入
        bot8p endpoint，sticky clarify 跨请求闭环，而非仅节点内部逻辑）。"""
        # 用内存 dict 模拟 langgraph_sessions 持久化（含 bot8p 字段过滤语义）
        store: dict[str, dict] = {}

        async def fake_load(cid):
            return dict(store.get(cid) or {})

        async def fake_save(cid, state):
            # 模拟 save_session 只持久化 bot8p PERSIST_FIELDS 中的多轮字段
            store[cid] = {
                k: state.get(k)
                for k in ("last_intent", "clarify_pending", "last_clarify_query")
                if state.get(k) is not None
            }

        captured: list[dict] = []

        async def fake_ainvoke(initial_state):
            captured.append(dict(initial_state))
            if len(captured) == 1:
                # 第一轮触发 clarify：clarify 是 transient intent，last_intent 保留业务意图
                return {
                    **initial_state,
                    "intent": "clarify",
                    "last_intent": "order_query",
                    "clarify_pending": True,
                    "response": "你要查哪天的订单？",
                }
            # 第二轮正常应答
            return {
                **initial_state,
                "intent": "order_query",
                "last_intent": "order_query",
                "clarify_pending": False,
                "response": "好的",
            }

        with (
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("apps.bot8p.main._audit.schedule_audit"),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("memory.session_store.load_session", new=fake_load),
            patch("memory.session_store.save_session", new=fake_save),
            patch("engine.graph.compiled_graph") as mock_graph,
        ):
            mock_graph.ainvoke = AsyncMock(side_effect=fake_ainvoke)
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r1 = await client.post(
                    "/api/chat", json={"query": "查订单", "session_id": "sess-j6"}
                )
                r2 = await client.post(
                    "/api/chat", json={"query": "今天的", "session_id": "sess-j6"}
                )

        assert r1.status_code != 401 and r2.status_code != 401
        assert len(captured) == 2
        # 第一轮初始 state 还没有上下文
        assert captured[0].get("clarify_pending") in (None, False)
        # 关键断言：第二轮恢复了上一轮业务 intent + clarify_pending（load 真正接入）
        assert captured[1]["clarify_pending"] is True
        assert captured[1]["last_intent"] == "order_query"
        # 第二轮非 clarify → clarify_pending 落库时已 reset 为 False（True→False 闭环）
        assert store["sess-j6"]["clarify_pending"] is False
        assert store["sess-j6"]["last_intent"] == "order_query"

    @pytest.mark.asyncio
    async def test_all_tools_failed_site_id_error(self):
        """全部工具失败且错误含 site_id → 部署配置提示。"""
        with (
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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

    @pytest.mark.asyncio
    async def test_initial_state_carries_operator_context(self):
        """D1/D2：初始 state 必须带 operator_id/store_id/store_ids，而非只设 paper_id。

        后续 dispatcher 启用 auth_gate / 上下文权限判断时依赖这三字段；只填 paper_id
        会让 operator 上下文在图内丢失。store_id 取当前 site_id（已过 D2 ∈ store_ids）。
        """
        scope = OperatorScope("op-test", ("site-001", "site-002"), "manager")
        captured: dict = {}

        async def _capture(state):
            captured.update(state)
            return {**state, "response": "ok", "intent": "knowledge", "agent_results": []}

        with (
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=scope)),
            patch("apps.bot8p.main._fast_path.try_fast_path", new_callable=AsyncMock, return_value=None),
            patch("core.config.UPSTREAM_AUTH_USERNAME", "site-001"),
            patch("engine.graph.compiled_graph") as mock_graph,
            patch("apps.bot8p.main._audit.schedule_audit"),
        ):
            mock_graph.ainvoke = AsyncMock(side_effect=_capture)
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/chat",
                    json={"query": "你好"},
                    headers={"Authorization": "Bearer ok", "X-Operator-Id": "op-test"},
                )

        assert resp.status_code == 200
        assert captured["operator_id"] == "op-test"
        assert captured["store_id"] == "site-001"
        assert captured["store_ids"] == ["site-001", "site-002"]


# ── lifespan 启动/关闭测试 ─────────────────────────────────


class TestLifespan:
    # F5：lifespan 自身显式调 register_fast_path_system_callers() 再断言就绪，
    # 不再依赖 import 副作用或测试预登记白名单。

    def test_build_alert_scheduler_registers_four_tasks(self):
        """[M2-T3.G] _build_alert_scheduler 注册恰好 4 个告警周期任务，名字/周期/jitter 锁定。"""
        from apps.bot8p.main import _build_alert_scheduler

        scheduler = _build_alert_scheduler()
        tasks = scheduler._tasks  # dict[name, PeriodicTask]
        assert set(tasks) == {
            "alert_check_tick",
            "alert_recovery_tick",
            "threshold_refresh_tick",
            "token_refresh_tick",
        }
        assert tasks["alert_check_tick"].interval_s == 300
        assert tasks["alert_check_tick"].jitter_s == 15
        assert tasks["alert_recovery_tick"].interval_s == 300
        assert tasks["threshold_refresh_tick"].interval_s == 3600
        assert tasks["threshold_refresh_tick"].jitter_s == 30
        assert tasks["token_refresh_tick"].interval_s == 600

    @pytest.mark.asyncio
    async def test_lifespan_starts_and_stops_scheduler(self):
        """[M2-T3.G] lifespan 启动 await scheduler.start()，退出 await scheduler.stop()。"""
        stub = _StubScheduler()
        with (
            patch("engine.nodes.router.register_app_router_config"),
            patch("apps.bot8p.main.preload_skills"),
            patch("engine.intent_cache.load_from_redis", new_callable=AsyncMock),
            patch("core.db_pool.get_pool", new_callable=AsyncMock),
            patch("apps.bot8p.main._ensure_bot8p_tables", new_callable=AsyncMock),
            patch("apps.bot8p.main._ensure_alert_schema", new_callable=AsyncMock),
            patch("apps.bot8p.main._build_alert_scheduler", return_value=stub),
            patch("core.tracing.flush", new_callable=AsyncMock),
            patch("apps.bot8p.main.close_client", new_callable=AsyncMock),
            patch("core.db_pool.close_pool", new_callable=AsyncMock),
            patch("core.redis_client.close_redis", new_callable=AsyncMock),
        ):
            from apps.bot8p.main import app as lifespan_app
            async with lifespan_app.router.lifespan_context(lifespan_app):
                assert stub.started is True
                assert stub.stopped is False
            assert stub.stopped is True

    @pytest.mark.asyncio
    async def test_startup_calls_subsystems(self):
        """lifespan 启动时依次调用 register_router、preload_skills、load_intent_cache、get_pool。"""
        # preload_skills 和 close_client 是 main.py 顶层 import，必须 patch 在消费者模块
        with (
            patch("engine.nodes.router.register_app_router_config") as mock_reg,
            patch("apps.bot8p.main.preload_skills") as mock_preload,
            patch("engine.intent_cache.load_from_redis", new_callable=AsyncMock) as mock_load_cache,
            patch("core.db_pool.get_pool", new_callable=AsyncMock) as mock_get_pool,
            # F7：表校验逻辑由 test_lifespan_ensure_tables.py 专测；此处只验子系统被调用，
            # 故 patch 掉，避免 CI（DB_NAME=bot8p）下走真实 acquire 路径碰 mock 池报错。
            patch("apps.bot8p.main._ensure_bot8p_tables", new_callable=AsyncMock),
            # M2-T3.G：告警表门 + 调度器另有专测；此处 patch 掉，避免对 mock 池跑真实
            # acquire / 启动真实后台 tick。_build_alert_scheduler 返回带 async start/stop 的桩。
            patch("apps.bot8p.main._ensure_alert_schema", new_callable=AsyncMock),
            patch("apps.bot8p.main._build_alert_scheduler", return_value=_StubScheduler()),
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
            # F7：见 test_startup_calls_subsystems —— 表校验另有专测，此处 patch 掉。
            patch("apps.bot8p.main._ensure_bot8p_tables", new_callable=AsyncMock),
            patch("apps.bot8p.main._ensure_alert_schema", new_callable=AsyncMock),
            patch("apps.bot8p.main._build_alert_scheduler", return_value=_StubScheduler()),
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
            patch("apps.bot8p.main.resolve_operator", new=AsyncMock(return_value=_TEST_SCOPE)),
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
