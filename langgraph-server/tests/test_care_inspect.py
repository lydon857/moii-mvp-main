"""inspect 字典 + 端点测试。"""

from __future__ import annotations

import asyncio

import pytest


@pytest.mark.asyncio
async def test_inspect_register_snapshot_unregister():
    """register → snapshot 有数据 → unregister → 没了。"""
    from apps.moii.services.care import inspect

    async def dummy():
        await asyncio.sleep(60)   # 长 sleep，让 task 保持 pending

    t = asyncio.create_task(dummy())
    try:
        handle = inspect.register("PC017", t)
        assert handle.client_id == "PC017"
        assert inspect.active_count() == 1

        snap = inspect.snapshot("PC017")
        assert snap["client_id"] == "PC017"
        assert snap["connected"] is True

        inspect.unregister(handle)
        assert inspect.active_count() == 0
        assert inspect.snapshot("PC017") is None
    finally:
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass


@pytest.mark.asyncio
async def test_inspect_update():
    """update 应能修改 last_pushed_balance 等字段。"""
    from apps.moii.services.care import inspect

    async def dummy():
        await asyncio.sleep(60)

    t = asyncio.create_task(dummy())
    try:
        handle = inspect.register("PC018", t)
        inspect.update("PC018", paper_id="M_XX", last_pushed_balance=12.5)

        snap = inspect.snapshot("PC018")
        assert snap["paper_id"] == "M_XX"
        assert snap["last_pushed_balance"] == 12.5

        inspect.unregister(handle)
    finally:
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass


@pytest.mark.asyncio
async def test_snapshot_returns_none_for_unknown():
    from apps.moii.services.care import inspect
    assert inspect.snapshot("NOT_EXIST") is None
    assert inspect.active_count() == 0


# ── 回归：同 client_id 重连竞态（旧 handle 不应误删新注册项）─────────


@pytest.mark.asyncio
async def test_unregister_old_handle_does_not_evict_new_registration():
    """模拟桌宠重连：A 还没 finally 时 B 来了 → A 的 unregister 不应碰到 B。

    旧实现按 client_id 盲删，B 会被一起清掉，导致 inspect 显示
    connected=False 但 B 的协程实际还在跑。
    """
    from apps.moii.services.care import inspect

    async def dummy():
        await asyncio.sleep(60)

    t_a = asyncio.create_task(dummy())
    t_b = asyncio.create_task(dummy())
    try:
        handle_a = inspect.register("PC_RACE", t_a)
        # B 来了，覆盖
        handle_b = inspect.register("PC_RACE", t_b)
        assert inspect.active_count() == 1   # 同 cid，仍只占 1 槽

        # A 终于跑到 finally，按旧逻辑会把 B 一起删
        inspect.unregister(handle_a)

        # ✓ 修复后：B 仍然在
        snap = inspect.snapshot("PC_RACE")
        assert snap is not None, "B 的注册被旧 handle 误删（race bug 未修）"
        assert snap["connected"] is True

        # 清理
        inspect.unregister(handle_b)
        assert inspect.snapshot("PC_RACE") is None
    finally:
        t_a.cancel()
        t_b.cancel()
        for t in (t_a, t_b):
            try:
                await t
            except asyncio.CancelledError:
                pass


@pytest.mark.asyncio
async def test_last_error_field_in_snapshot():
    """handler 退出原因应能通过 inspect 暴露给运维（含 ring buffer）。"""
    from apps.moii.services.care import inspect

    async def dummy():
        await asyncio.sleep(60)

    t = asyncio.create_task(dummy())
    try:
        handle = inspect.register("PC_ERR", t)
        snap = inspect.snapshot("PC_ERR")
        assert "last_error" in snap and snap["last_error"] is None
        assert snap["last_errors"] == []

        # 第一条
        inspect.append_last_error("PC_ERR", "billing.session 调用失败", _now=100)
        snap = inspect.snapshot("PC_ERR")
        assert snap["last_error"] == "billing.session 调用失败"
        assert snap["last_errors"] == [{"at": 100, "msg": "billing.session 调用失败"}]

        # 第二条 → 末尾覆盖 last_error 兼容字段，但 ring buffer 保留两条
        inspect.append_last_error("PC_ERR", "billing.balance 失败", _now=200)
        snap = inspect.snapshot("PC_ERR")
        assert snap["last_error"] == "billing.balance 失败"
        assert len(snap["last_errors"]) == 2

        inspect.unregister(handle)
    finally:
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass


# ── P2#9 ring buffer cap ─────────────────────────────────


@pytest.mark.asyncio
async def test_last_errors_ring_buffer_truncates_to_cap():
    """append 超过 cap (5) 条后，应只保留最近 5 条且按时序。"""
    from apps.moii.services.care import inspect

    async def dummy():
        await asyncio.sleep(60)

    t = asyncio.create_task(dummy())
    try:
        handle = inspect.register("PC_RING", t)
        # 写 8 条
        for i in range(1, 9):
            inspect.append_last_error("PC_RING", f"err-{i}", _now=i * 100)
        snap = inspect.snapshot("PC_RING")
        # 仅保留最近 5 条（4-8），时序保持
        assert len(snap["last_errors"]) == 5
        assert [e["msg"] for e in snap["last_errors"]] == \
               ["err-4", "err-5", "err-6", "err-7", "err-8"]
        assert snap["last_error"] == "err-8"   # 兼容字段取末尾
        inspect.unregister(handle)
    finally:
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass


@pytest.mark.asyncio
async def test_append_last_error_unknown_client_is_noop():
    """对未 register 的 client_id append 不应抛异常。"""
    from apps.moii.services.care import inspect
    # 不应抛
    inspect.append_last_error("NOT_THERE", "should be ignored")
    assert inspect.snapshot("NOT_THERE") is None
