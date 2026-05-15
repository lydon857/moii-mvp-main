"""api_care.py 端点测试 — 鉴权 / 校验 / 灰度 / 重连风暴 / queue 满。

NOTE: 不走 ASGITransport — 它在 SSE 永不结束的场景下会 buffer 整个响应导致死锁。
对需要看 SSE 流的测试，直接调 stream() 拿 StreamingResponse.body_iterator。
"""

from __future__ import annotations

import asyncio
import os

import pytest

os.environ.setdefault("CARE_ENABLED", "true")
os.environ.setdefault("CARE_RECHECK_INTERVAL_MINUTES", "0.0167")   # 1s 加速测试
os.environ.setdefault("CARE_BUFFER_MINUTES", "99999")
os.environ.setdefault("CARE_SSE_KEEPALIVE_SEC", "1")


def _mk_mock(*, balance=12.0, online_status=1, online=True, area="电竞区", area_id="a1"):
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
            ]}}
        if name == "billing.consume":
            return {"success": True, "data": {"data": []}}
        return {"success": False}

    return mock_execute_tool, state


def _reload_api():
    """每个测试动态重载 config + api_care，让 monkeypatch.setenv 生效。"""
    import importlib
    from core import config as _cfg
    importlib.reload(_cfg)
    from apps.moii import api_care as _api
    importlib.reload(_api)
    return _api


# ── P0#2 client_id 格式校验 ─────────────────────────────


@pytest.mark.asyncio
async def test_stream_rejects_bad_client_id_format(monkeypatch):
    """非 PC/VIP+数字 格式 → 400，不开协程、不调上游。"""
    api = _reload_api()
    calls = []

    async def mock(name, args):
        calls.append(name)
        return {"success": True, "data": {}}

    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)

    bad_ids = [
        "../../etc/passwd",
        "PC123456",       # 6 位数字超出
        "PC",             # 缺数字
        "VIPABC",         # 字母而非数字
        "DESKTOP-X1",     # 非 PC/VIP 前缀
        "A" * 100,        # 长度攻击
        "",
        "   ",
    ]
    for bad in bad_ids:
        resp = await api.stream(client_id=bad)
        assert resp.status_code == 400, f"应拒绝 client_id={bad!r}，实得 {resp.status_code}"

    # 应 0 次上游调用
    assert calls == [], f"格式不符的 client_id 不应触发上游调用，实得 {calls}"


@pytest.mark.asyncio
async def test_stream_accepts_normalized_client_id(monkeypatch):
    """PC017 / vip01 / Pc99999 等合法格式 → 200。"""
    api = _reload_api()
    mock, _ = _mk_mock(online_status=0)   # 让 handle_session 立刻退，加速测试
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)

    for good in ["PC017", "vip01", "Pc99999", "VIP12345"]:
        resp = await api.stream(client_id=good)
        assert resp.status_code == 200, f"合法 {good!r} 应被接受"
        # 关掉
        await resp.body_iterator.aclose()


@pytest.mark.asyncio
async def test_inspect_rejects_bad_client_id_format(monkeypatch):
    monkeypatch.setenv("CARE_DEBUG_TOKEN", "secret")
    api = _reload_api()
    resp = await api.inspect_endpoint(client_id="../../etc", x_internal_token="secret")
    assert resp.status_code == 400


# ── P1#3 CARE_ENABLED=false → 404 隐藏功能存在 ───────────


@pytest.mark.asyncio
async def test_disabled_returns_404_not_503(monkeypatch):
    """CARE_ENABLED=false → 404 (跟 nginx /v1/care/inspect 一致，对外伪装不存在)。"""
    monkeypatch.setenv("CARE_ENABLED", "false")
    api = _reload_api()

    resp1 = await api.stream(client_id="PC017")
    assert resp1.status_code == 404
    # body 应不暴露 "set CARE_ENABLED=true" 这类 hint
    import json as _json
    body = _json.loads(resp1.body.decode())
    assert "CARE_ENABLED" not in str(body)
    assert "hint" not in body

    resp2 = await api.inspect_endpoint(client_id="PC017", x_internal_token="any")
    assert resp2.status_code == 404


# ── inspect token 边界 ─────────────────────────────────


@pytest.mark.asyncio
async def test_inspect_with_empty_debug_token_is_fail_closed(monkeypatch):
    """CARE_DEBUG_TOKEN="" → 即使带任何 X-Internal-Token 都返 403（fail-closed）。"""
    monkeypatch.setenv("CARE_DEBUG_TOKEN", "")   # 空
    api = _reload_api()

    for tok in (None, "", "any-value", "0"):
        resp = await api.inspect_endpoint(client_id="PC017", x_internal_token=tok)
        assert resp.status_code == 403, f"token={tok!r} 应 403，实得 {resp.status_code}"


@pytest.mark.asyncio
async def test_inspect_with_wrong_token_returns_403(monkeypatch):
    monkeypatch.setenv("CARE_DEBUG_TOKEN", "the-secret")
    api = _reload_api()
    resp = await api.inspect_endpoint(client_id="PC017", x_internal_token="WRONG")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_inspect_with_correct_token_returns_data(monkeypatch):
    """正确 token + 合法 client_id → 即使没活跃 session 也返 200（connected=False）。"""
    monkeypatch.setenv("CARE_DEBUG_TOKEN", "the-secret")
    api = _reload_api()
    resp = await api.inspect_endpoint(client_id="PC017", x_internal_token="the-secret")
    # FastAPI dict response 不是 JSONResponse，没有 status_code 属性 → 直接是 dict
    assert isinstance(resp, dict)
    assert resp["code"] == 0
    assert resp["data"]["session"] == {"connected": False}


# ── P1#4 Queue 满 → 关连接而非 silent drop ───────────────


def test_emit_to_queue_normal_path():
    """queue 没满 → put 成功，返 True，sentinel 不入队。"""
    from apps.moii.api_care import _emit_to_queue
    q = asyncio.Queue(maxsize=3)
    sentinel = object()

    assert _emit_to_queue(q, {"a": 1}, sentinel) is True
    assert q.qsize() == 1


def test_emit_to_queue_full_pushes_sentinel():
    """queue 满 → 入 sentinel 关连接（payload 被舍弃，但客户端会重连）。"""
    from apps.moii.api_care import _emit_to_queue
    q = asyncio.Queue(maxsize=2)
    sentinel = object()

    q.put_nowait({"old": 1})
    q.put_nowait({"old": 2})
    assert q.full()

    # 已满，新 emit 应入 sentinel（丢一条旧的腾位置）
    ok = _emit_to_queue(q, {"new": 3}, sentinel)
    assert ok is False
    # queue 末尾应是 sentinel
    items = []
    while not q.empty():
        items.append(q.get_nowait())
    assert sentinel in items, f"sentinel 应入队让 gen 关连接，实际 queue={items}"


def test_emit_to_queue_full_with_sentinel_already_drops_oldest():
    """边界：queue 满 + 第一次 put sentinel 也满（理论上 _emit_to_queue 自我递归触发不到，
    但同一函数走第二条 fallback 路径要保证 sentinel 一定入队）。"""
    from apps.moii.api_care import _emit_to_queue
    q = asyncio.Queue(maxsize=1)
    sentinel = object()

    q.put_nowait({"old": 1})

    ok = _emit_to_queue(q, {"new": 2}, sentinel)
    assert ok is False
    # queue 唯一槽位应是 sentinel
    last = q.get_nowait()
    assert last is sentinel


@pytest.mark.asyncio
async def test_queue_full_closes_session_e2e(monkeypatch):
    """端到端：emit 触发 queue full → gen 收到 sentinel → SSE 主动关，
    不在 keepalive 周期里假死。"""
    monkeypatch.setenv("CARE_SSE_QUEUE_MAXSIZE", "2")
    api = _reload_api()

    pushed_event = asyncio.Event()

    async def fake_handle_session(client_id, emit):
        # 不 yield 控制权地连推 5 条 → 必触发 queue full → emit 走 sentinel 路径
        # await emit 本身会让出控制权，但因为 put_nowait 是同步、立刻完成，
        # 先把 5 条都塞完（用 list 收集 coros 同步 await）
        for i in range(5):
            await emit({"i": i, "type": "care_low_balance", "facts": {}, "packages": [], "text": "x", "id": f"x{i}", "created_at": 0})
        pushed_event.set()
        await asyncio.sleep(60)   # 卡住，让 gen 主动关

    monkeypatch.setattr("apps.moii.api_care.handle_session", fake_handle_session)

    resp = await api.stream(client_id="PC017")
    assert resp.status_code == 200

    received_chunks = []
    async def _drain():
        async for c in resp.body_iterator:
            received_chunks.append(c if isinstance(c, bytes) else c.encode())

    await asyncio.wait_for(_drain(), timeout=3.0)
    # gen 自然关了循环（sentinel 触发），无超时
    full = b"".join(received_chunks)
    # 至少应见到 care_notification 或直接 sentinel 关——总之不能空
    # （即使 5 条全被丢，至少 sentinel 会让 gen 立刻退）
    # 但最稳的断言是：response 已经被关闭（_drain 自然结束，没 timeout）— 已通过
    # 顺带验证 inspect 已 unregister
    from apps.moii.services.care import inspect as _ins
    assert _ins.get("PC017") is None


# ── P1#6 同 client_id 重连：cancel 旧 task ───────────────


@pytest.mark.asyncio
async def test_reconnect_storm_cancels_old_task(monkeypatch):
    """同 client_id 第二次连接 → 第一次的 task 应被 cancel + await，
    保证同一时刻只有一个活跃 session_task。"""
    api = _reload_api()
    from apps.moii.services.care import inspect as _ins

    started = []

    async def slow_handler(client_id, emit):
        started.append(client_id)
        try:
            await asyncio.sleep(60)   # 长 sleep 模拟 sleep 中
        except asyncio.CancelledError:
            raise

    monkeypatch.setattr("apps.moii.api_care.handle_session", slow_handler)

    # 第一次连接
    resp1 = await api.stream(client_id="PC017")
    assert resp1.status_code == 200
    # 让 task 真正开始
    await asyncio.sleep(0.05)
    handle1 = _ins.get("PC017")
    assert handle1 is not None
    assert handle1.task and not handle1.task.done()

    # 第二次连接，应 cancel 旧 task
    resp2 = await api.stream(client_id="PC017")
    assert resp2.status_code == 200
    await asyncio.sleep(0.05)
    handle2 = _ins.get("PC017")
    assert handle2 is not None
    assert handle2 is not handle1, "应 register 一个新的 handle"
    # 旧 task 应已被 cancel
    assert handle1.task.done(), "P1#6 失败：旧 task 没被 cancel"

    # 清理
    await resp1.body_iterator.aclose()
    await resp2.body_iterator.aclose()


# ── P2#12 done_callback 立刻 unregister ─────────────────


@pytest.mark.asyncio
async def test_done_callback_immediately_unregisters(monkeypatch):
    """handle_session 自然 return → inspect.unregister 应在 done_callback 触发，
    不必等 gen() 收到 sentinel + 跑 finally。"""
    api = _reload_api()
    from apps.moii.services.care import inspect as _ins

    mock, _ = _mk_mock(online_status=0)   # 立即退出
    monkeypatch.setattr("apps.moii.services.care.handler.execute_tool", mock)

    resp = await api.stream(client_id="PC017")
    assert resp.status_code == 200

    # handle_session 立即 return → done_callback 应在很短时间内触发并 unregister
    # 给 0.2s 让 task 跑完
    await asyncio.sleep(0.2)

    handle = _ins.get("PC017")
    # done_callback 已 unregister，inspect 应查不到
    assert handle is None, "P2#12 失败：done_callback 没立即 unregister"

    await resp.body_iterator.aclose()
