"""care 极简版 handle_session 协程测试。

mock 上游 execute_tool 模拟各种 8 圈接口返回，验证状态机分支。
"""

from __future__ import annotations

import asyncio
import os

import pytest

os.environ.setdefault("CARE_ENABLED", "true")
os.environ.setdefault("CARE_RECHECK_INTERVAL_MINUTES", "0.0167")   # 1s 加速测试
os.environ.setdefault("CARE_BUFFER_MINUTES", "99999")              # 让 delay 永远夹到下限


def _mk_mock(*, balance=12.0, online_status=1, online=True, area="电竞区", area_id="a1"):
    """造一个 stateful mock：mutable state 让测试中途切换。"""
    state = {
        "balance": balance,
        "online_status": online_status,
        "online": online,
        "area_name": area,
        "area_id": area_id,
    }

    async def mock_execute_tool(name, args):
        if name == "billing.session":
            return {"success": True, "data": {
                "paper_id": "M_TEST",
                "online_status": state["online_status"],
                "area_name": state["area_name"],
                "client_name": "PC017",
            }}
        if name == "billing.balance":
            return {"success": True, "data": {
                "total_balance": state["balance"],
                "area_name": state["area_name"],
                "area_id": state["area_id"],
                "online": state["online"],
            }}
        if name == "billing.package":
            return {"success": True, "data": {"data": [
                {"name": "充100送20", "amount": 100},
                {"name": "充200送50", "amount": 200},
            ]}}
        if name == "billing.consume":
            return {"success": True, "data": {"data": [
                {"type": "recharge", "amount": 200},
            ]}}
        return {"success": False}

    return mock_execute_tool, state


# ── 1. 上机 + 首次推送 ──────────────────────────────────


@pytest.mark.asyncio
async def test_first_push_after_trigger(monkeypatch):
    """余额低 + 第一次到点 → 推送。"""
    mock, _ = _mk_mock(balance=12.0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    received = []
    async def emit(payload):
        received.append(payload)

    from apps.moii.services.care.handler import handle_session
    task = asyncio.create_task(handle_session("PC017", emit))
    # 等首次到点（recheck=3s, balance<target 所以 delay=max(3, neg)=3）
    await asyncio.sleep(2)
    task.cancel()

    assert len(received) == 1
    assert received[0]["type"] == "care_low_balance"
    assert received[0]["facts"]["current_balance"] == 12.0


# ── 2. 不在线 → 不推送 ───────────────────────────────────


@pytest.mark.asyncio
async def test_no_push_when_offline(monkeypatch):
    """billing.session 返 online_status=0 → 立即退出，无推送。"""
    mock, _ = _mk_mock(online_status=0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    await handle_session("PC017", emit)   # 直接 await，应立即返回
    assert received == []


@pytest.mark.asyncio
async def test_no_push_when_balance_offline(monkeypatch):
    """billing.balance 返 online=false → 立即退出。"""
    mock, _ = _mk_mock(online=False)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    await handle_session("PC017", emit)
    assert received == []


# ── 3. 挂机 (online_status=2) 仍监测 ───────────────────


@pytest.mark.asyncio
async def test_idle_session_still_monitors(monkeypatch):
    """online_status=2（挂机）应该仍然推送（挂机消耗余额）。"""
    mock, _ = _mk_mock(balance=12.0, online_status=2)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    task = asyncio.create_task(handle_session("PC017", emit))
    await asyncio.sleep(2)
    task.cancel()

    assert len(received) == 1


# ── 4. 充值后又低 → 再推 ────────────────────────────────


@pytest.mark.asyncio
async def test_rebound_pushes_again_after_recharge(monkeypatch):
    """低 → 推 → 充值 → 又低 → 应再推一次。"""
    mock, state = _mk_mock(balance=12.0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    task = asyncio.create_task(handle_session("PC017", emit))
    # 等第 1 次推送（约 3s）
    await asyncio.sleep(2)
    assert len(received) == 1

    # 模拟充值
    state["balance"] = 100.0
    # 等下个 recheck（3s）→ balance>25 → 重置 last_pushed
    await asyncio.sleep(2)
    assert len(received) == 1   # 仍是 1

    # 模拟玩到又低
    state["balance"] = 11.0
    # 等再下个 recheck → balance<25 + last_pushed=None → 推第 2 次
    await asyncio.sleep(2)
    assert len(received) == 2

    task.cancel()


# ── 5. 不充值持续低 → 只推一次 ────────────────────────────


@pytest.mark.asyncio
async def test_no_rebound_no_second_push(monkeypatch):
    """低 → 推 → 不充值持续低 → 不再推。"""
    mock, state = _mk_mock(balance=12.0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    task = asyncio.create_task(handle_session("PC017", emit))
    await asyncio.sleep(2)
    assert len(received) == 1

    # 余额继续低（甚至再降）
    state["balance"] = 8.0
    await asyncio.sleep(2)
    # 仍只 1 次（last_pushed 没被重置）
    assert len(received) == 1

    state["balance"] = 5.0
    await asyncio.sleep(2)
    assert len(received) == 1

    task.cancel()


# ── 6. 下机自动停 ────────────────────────────────────────


@pytest.mark.asyncio
async def test_offline_terminates_session(monkeypatch):
    """推过后用户下机 → balance.online=false → 协程 return。"""
    mock, state = _mk_mock(balance=12.0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    task = asyncio.create_task(handle_session("PC017", emit))
    await asyncio.sleep(2)
    assert len(received) == 1

    # 用户下机
    state["online"] = False
    await asyncio.sleep(2)

    # 协程应该已经 return（task done）
    assert task.done()
    # 不会有更多推送
    assert len(received) == 1


# ── 场景 4: 高余额上机不推（balance > FIRE_THRESHOLD）─────


@pytest.mark.asyncio
async def test_high_balance_first_check_no_push(monkeypatch):
    """初始余额 100 > FIRE_THRESHOLD(25) → 第一次复查就不推。"""
    mock, _ = _mk_mock(balance=100.0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    task = asyncio.create_task(handle_session("PC_HIGH", emit))
    await asyncio.sleep(3)   # 等过两次 recheck
    task.cancel()

    # 一次都不该推
    assert len(received) == 0


# ── 场景 7: 边界余额（恰好 = FIRE_THRESHOLD）─────────────


@pytest.mark.asyncio
async def test_balance_exactly_at_threshold(monkeypatch):
    """余额 = 25 (= FIRE_THRESHOLD) → `balance > 25` 为 false → 视为低 → 推。"""
    mock, _ = _mk_mock(balance=25.0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    task = asyncio.create_task(handle_session("PC_BOUND", emit))
    await asyncio.sleep(2)
    task.cancel()

    # balance(25) > FIRE_THRESHOLD(25) 是 false → 推
    assert len(received) == 1
    assert received[0]["facts"]["current_balance"] == 25.0


@pytest.mark.asyncio
async def test_balance_just_above_threshold(monkeypatch):
    """余额 = 25.01 (> FIRE_THRESHOLD) → 不推。"""
    mock, _ = _mk_mock(balance=25.01)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    task = asyncio.create_task(handle_session("PC_BOUND2", emit))
    await asyncio.sleep(2)
    task.cancel()

    assert len(received) == 0


# ── 场景 8: 客户机无人上机（online_status=0）────────────


@pytest.mark.asyncio
async def test_no_session_when_status_zero(monkeypatch):
    """queryClientUser 返 online_status=0（激活但未上机）→ 协程立即退出。"""
    mock, _ = _mk_mock(online_status=0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    # 直接 await 应该立即返回（不会卡 sleep）
    await asyncio.wait_for(handle_session("PC_NOUSER", emit), timeout=2)
    assert received == []


# ── 场景 7 边界: 余额刚到 TARGET 时的递归保护 ────────────


@pytest.mark.asyncio
async def test_balance_below_target_clamped_to_recheck(monkeypatch):
    """余额 < TARGET，公式 delay 为负，应夹到 recheck 下限。

    验证不会因为 delay≤0 而疯狂 fire（CPU 100%）。
    """
    mock, _ = _mk_mock(balance=5.0)   # 远低于 TARGET=15 默认值
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    received = []
    async def emit(payload): received.append(payload)

    from apps.moii.services.care.handler import handle_session
    task = asyncio.create_task(handle_session("PC_LOW", emit))
    await asyncio.sleep(3)
    task.cancel()

    # 推 1 次（首次），之后进 recheck 等待充值，不疯狂 fire
    assert len(received) == 1


# ── 场景 9: SSE keepalive（端到端通过 api_care 测）────────


@pytest.mark.asyncio
async def test_sse_keepalive_emitted_when_idle(monkeypatch):
    """长连接静默期间应每 KEEPALIVE_SEC 发一次 `: keepalive` 注释行。

    NOTE: 不走 ASGITransport — 它在 SSE 永不结束的场景下会 buffer 整个响应导致死锁；
          直接读 StreamingResponse.body_iterator，等价于真实 SSE 端点的产出。
          必须让 handle_session 长存（高余额 + 在线），否则修复 P0#1 后
          SSE 会因 session 退出立刻关连接，永远收不到 keepalive。
    """
    monkeypatch.setenv("CARE_SSE_KEEPALIVE_SEC", "1")

    import importlib
    from core import config as _cfg
    importlib.reload(_cfg)
    from apps.moii import api_care as _api
    importlib.reload(_api)

    # 高余额 + 在线 → handle_session 进入 sleep recheck 循环（不退出、不推送）
    mock, _ = _mk_mock(balance=100.0, online_status=1)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)
    monkeypatch.setattr("apps.moii.services.care.notification.execute_tool", mock)

    response = await _api.stream(client_id="PC1701")
    assert response.status_code == 200
    assert "text/event-stream" in response.headers.get("content-type", "")

    received: list = []

    async def _drain_until_keepalive():
        async for chunk in response.body_iterator:
            received.append(chunk if isinstance(chunk, bytes) else chunk.encode())
            if b": keepalive" in b"".join(received):
                return
            if sum(len(c) for c in received) > 500:
                return  # 防失控

    try:
        # keepalive=1s, 给 3s 上限即可
        await asyncio.wait_for(_drain_until_keepalive(), timeout=3.0)
    finally:
        # body_iterator 是无限 generator，关闭让 finally(cancel session_task) 跑到
        await response.body_iterator.aclose()

    full = b"".join(received)
    assert b": keepalive" in full, f"未收到 keepalive，实际: {full[:300]!r}"


# ── P0 回归: handle_session 退出 → SSE 应主动关，不再发 keepalive 假活 ──


@pytest.mark.asyncio
async def test_sse_closes_when_session_dies(monkeypatch):
    """handle_session 死了（异常 / 业务退出）→ SSE generator 应立即结束，
    而不是继续发 keepalive 让客户端误以为正常工作。

    旧实现 bug：gen() 只看 queue 不看 task，task 死了 SSE 永远在发 keepalive，
    客户端"silent broken"——这是文档承诺"连接断 = 状态自动清理"的反义词。
    """
    # keepalive 设大（5s）—— 如果 fix 生效，generator 在 << 5s 内主动关
    # 如果 fix 失效，会被 wait_for(2s) 超时 catch
    monkeypatch.setenv("CARE_SSE_KEEPALIVE_SEC", "5")

    import importlib
    from core import config as _cfg
    importlib.reload(_cfg)
    from apps.moii import api_care as _api
    importlib.reload(_api)

    # online_status=0 → handle_session 第一步就 return（"无在线用户"）
    mock, _ = _mk_mock(online_status=0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)

    response = await _api.stream(client_id="PC1702")
    assert response.status_code == 200

    received: list = []

    async def _drain():
        async for chunk in response.body_iterator:
            received.append(chunk)

    # 应在 << keepalive(5s) 内自然结束；给 2s 上限
    await asyncio.wait_for(_drain(), timeout=2.0)

    full = b"".join(c if isinstance(c, bytes) else c.encode() for c in received)
    assert b": keepalive" not in full, (
        f"P0#1 回归失败：handle_session 已退出但 SSE 仍发 keepalive 假活：{full[:200]!r}"
    )


# ── P2 回归: handler 退出原因应通过 inspect.last_error 暴露 ──────


@pytest.mark.asyncio
async def test_handler_writes_last_error_on_exit(monkeypatch):
    """各退出路径应在 inspect 里留下可读的退出原因（部署期排错用）。"""
    from apps.moii.services.care import inspect as care_inspect
    from apps.moii.services.care.handler import handle_session

    # 场景 a：online_status=0 → 应留 last_error 提示非在线
    mock_a, _ = _mk_mock(online_status=0)
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock_a)

    async def dummy():
        await asyncio.sleep(60)

    holder_task = asyncio.create_task(dummy())
    try:
        handle = care_inspect.register("PC_ERR1", holder_task)
        await handle_session("PC_ERR1", lambda p: asyncio.sleep(0))
        snap = care_inspect.snapshot("PC_ERR1")
        assert snap["last_error"] is not None
        assert "online_status" in snap["last_error"]
        care_inspect.unregister(handle)
    finally:
        holder_task.cancel()
        try:
            await holder_task
        except asyncio.CancelledError:
            pass

    # 场景 b：billing.session 整个失败 → 应留 last_error
    async def mock_fail(name, args):
        return {"success": False, "error": "网络挂了"}

    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock_fail)

    holder_task = asyncio.create_task(dummy())
    try:
        handle = care_inspect.register("PC_ERR2", holder_task)
        await handle_session("PC_ERR2", lambda p: asyncio.sleep(0))
        snap = care_inspect.snapshot("PC_ERR2")
        assert snap["last_error"] is not None
        assert "billing.session" in snap["last_error"]
        care_inspect.unregister(handle)
    finally:
        holder_task.cancel()
        try:
            await holder_task
        except asyncio.CancelledError:
            pass
