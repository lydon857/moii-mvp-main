"""M2-T1.E：auth.py per-store 化 —— site_id 来源 + token 缓存按店分槽。

纯测试（无 DB / 无网络）：monkeypatch token 获取 seam（_acquire_token）与
request_upstream，仅验证 site_id 选取（scope 分支 vs M1 单 env 回退）与 per-store
缓存命中。真正的 DB 凭据读取 + 解密属 M2-T3 Task F，本测试不触达。
"""
from __future__ import annotations

import pytest

import apps.bot8p.tools.auth as auth
from apps.bot8p.auth_operator import OperatorScope
from apps.bot8p.scope import operator_scope


@pytest.fixture(autouse=True)
def _reset_cache(monkeypatch):
    # 隔离：清空 per-store token 缓存 + 强制 auth 启用
    auth._token_cache.clear()
    monkeypatch.setattr(auth, "UPSTREAM_AUTH_ENABLED", True)
    yield
    auth._token_cache.clear()


def test_resolve_site_id_uses_env_username_without_scope():
    # 无 scope：M1 单店路径，site_id = 上游 env username
    assert auth._resolve_site_id() == auth.UPSTREAM_AUTH_USERNAME


@pytest.mark.asyncio
async def test_resolve_site_id_uses_store_id_under_system_scope():
    # system scope：site_id 取自 scope.store_ids[0]，而非 env username
    async with operator_scope(OperatorScope("system:alert", ("S1",), "system")):
        assert auth._resolve_site_id() == "S1"
    # 退出 scope 后回退 M1 路径
    assert auth._resolve_site_id() == auth.UPSTREAM_AUTH_USERNAME


@pytest.mark.asyncio
async def test_get_token_caches_per_store_under_scope(monkeypatch):
    # token 获取 seam 被打桩为按 site_id 返回固定 token；验证按店分槽缓存命中
    calls: list[str] = []

    async def fake_acquire(client, site_id):
        calls.append(site_id)
        return f"tok-{site_id}", 1e18  # 远期过期

    monkeypatch.setattr(auth, "_acquire_token", fake_acquire)

    async with operator_scope(OperatorScope("system:alert", ("S1",), "system")):
        t1 = await auth.get_token(client=None)
        assert t1 == "tok-S1"
        # 第二次命中缓存，不再触发 acquire
        t1b = await auth.get_token(client=None)
        assert t1b == "tok-S1"

    # 不同店走不同缓存槽
    async with operator_scope(OperatorScope("system:alert", ("S2",), "system")):
        t2 = await auth.get_token(client=None)
        assert t2 == "tok-S2"

    assert calls == ["S1", "S2"]            # S1 只 acquire 一次（第二次命中缓存）


@pytest.mark.asyncio
async def test_get_token_no_scope_uses_env_slot(monkeypatch):
    # 无 scope：M1 路径，缓存槽键 = env username
    async def fake_acquire(client, site_id):
        return f"tok-{site_id}", 1e18

    monkeypatch.setattr(auth, "_acquire_token", fake_acquire)

    t = await auth.get_token(client=None)
    assert t == f"tok-{auth.UPSTREAM_AUTH_USERNAME}"
    assert auth.UPSTREAM_AUTH_USERNAME in auth._token_cache
