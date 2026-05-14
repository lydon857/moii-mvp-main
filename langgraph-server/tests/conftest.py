"""bot8p 测试共享 fixtures。"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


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
    """patch apps.bot8p.audit.get_pool 为 async 函数返回 mock pool。"""
    mock_conn = AsyncMock()

    class _FakeAcquire:
        """模拟 asyncpg pool.acquire() 返回的 async context manager。"""
        async def __aenter__(self):
            return mock_conn
        async def __aexit__(self, *args):
            return False

    mock_pool = MagicMock()
    mock_pool.acquire.return_value = _FakeAcquire()

    async def _fake_get_pool():
        return mock_pool

    with patch("apps.bot8p.audit.get_pool", side_effect=_fake_get_pool):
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
