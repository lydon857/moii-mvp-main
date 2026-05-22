"""共享 pytest fixtures。

合并自两个分支：
- v0.4.1 care 极简版：清进程内 inspect 字典（无 Redis state，重启即清）
- bot8p：reset auth 状态 + 多个上游 mock fixture
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ── care 极简版 ──────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_care_state():
    """每个 test 前后清干净 care 进程内状态。"""
    from apps.moii.services.care import inspect as _ins
    _ins._active.clear()
    yield
    _ins._active.clear()


# ── bot8p ────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_auth_state():
    """每个测试前重置 auth 模块级全局 token 缓存。"""
    import apps.bot8p.tools.auth as auth_mod

    auth_mod._token = None
    auth_mod._token_expires_at = 0.0
    yield
    auth_mod._token = None
    auth_mod._token_expires_at = 0.0


@pytest.fixture
def mock_auth_request():
    """patch auth_request 在所有消费模块的本地引用，使用同一个 mock 对象。"""
    shared_mock = AsyncMock(return_value={"code": 200, "data": {}})
    with (
        patch("apps.bot8p.tools.manager.auth_request", shared_mock),
        patch("apps.bot8p.tools.order.auth_request", shared_mock),
        patch("apps.bot8p.tools.goods.auth_request", shared_mock),
    ):
        yield shared_mock


@pytest.fixture
def mock_execute_tool():
    """patch engine.tool_registry.execute_tool 为 AsyncMock。"""
    with patch("engine.tool_registry.execute_tool", new_callable=AsyncMock) as m:
        yield m


@pytest.fixture
def mock_get_pool():
    """patch apps.bot8p.audit.get_pool_for_dual_write 为 async 函数返回 mock pool。

    F7：audit 双写 moii + bot8p 两库，故 executemany 每批被调 len(DUAL_WRITE_DBS) 次；
    两库返回同一 mock pool/conn，断言用 call_count 而非 assert_called_once。
    """
    mock_conn = AsyncMock()

    class _FakeAcquire:
        """模拟 asyncpg pool.acquire() 返回的 async context manager。"""
        async def __aenter__(self):
            return mock_conn
        async def __aexit__(self, *args):
            return False

    mock_pool = MagicMock()
    mock_pool.acquire.side_effect = lambda: _FakeAcquire()

    async def _fake_get_pool(target_db=None):
        return mock_pool

    with patch("apps.bot8p.audit.get_pool_for_dual_write", side_effect=_fake_get_pool):
        yield mock_pool, mock_conn


@pytest.fixture
def mock_get_llm():
    """patch core.llm.get_llm 返回可配置 mock LLM。"""
    mock_llm = MagicMock()
    with patch("apps.bot8p.agents.base.get_llm", return_value=mock_llm):
        yield mock_llm


@pytest.fixture
def env_site_id():
    """patch UPSTREAM_AUTH_USERNAME 为测试值。"""
    with patch("apps.bot8p.tools.utils.UPSTREAM_AUTH_USERNAME", "test-site-001"):
        yield "test-site-001"


# ── F5：SYSTEM_TOOL_ALLOWLIST 隔离 ────────────────────────


@pytest.fixture(autouse=True)
def _reset_system_tool_allowlist():
    """每个 test 后清空系统白名单，防 register_system_caller 跨用例泄漏。"""
    from engine.tool_registry import SYSTEM_TOOL_ALLOWLIST

    yield
    SYSTEM_TOOL_ALLOWLIST.clear()
