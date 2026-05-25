import asyncio
import pytest
from engine.scheduler import PeriodicTask, Scheduler


@pytest.mark.asyncio
async def test_run_once_invokes_fn_exactly_once():
    calls = []
    sched = Scheduler()
    sched.register(PeriodicTask(name="t", fn=lambda: _record(calls), interval_s=300))
    await sched.run_once("t")
    assert calls == [1]


async def _record(calls):
    calls.append(1)


@pytest.mark.asyncio
async def test_tick_exception_does_not_kill_loop():
    state = {"n": 0}

    async def boom():
        state["n"] += 1
        raise RuntimeError("tick boom")

    sched = Scheduler()
    sched.register(PeriodicTask(name="t", fn=boom, interval_s=0.01))
    await sched.start()
    await asyncio.sleep(0.05)
    await sched.stop(timeout_s=1.0)
    assert state["n"] >= 2  # 单 tick 失败未杀循环


@pytest.mark.asyncio
async def test_max_consecutive_failures_escalates():
    incidents = []

    async def boom():
        raise RuntimeError("x")

    sched = Scheduler(on_incident=lambda name, n: incidents.append((name, n)))
    sched.register(PeriodicTask(name="t", fn=boom, interval_s=0.01, max_consecutive_failures=3))
    await sched.start()
    await asyncio.sleep(0.1)
    await sched.stop(timeout_s=1.0)
    assert incidents and incidents[0][1] >= 3


@pytest.mark.asyncio
async def test_stop_cancels_tasks_within_timeout():
    sched = Scheduler()

    async def slow():
        await asyncio.sleep(100)

    sched.register(PeriodicTask(name="t", fn=slow, interval_s=0.01))
    await sched.start()
    await asyncio.sleep(0.02)
    await sched.stop(timeout_s=0.5)  # 不应挂死
    assert sched.is_stopped()        # 任务确认 done 后才 True（非靠标志位假装）


@pytest.mark.asyncio
async def test_loop_never_logs_raw_exception_text(caplog):
    # 安全（sec review）：tick 异常 repr 可能含凭据/上游明文 —— _loop 只能经 on_incident(name,count)
    # 上报，禁 logger.exception(raw) / 把异常文本写日志，防泄露。
    secret = "tok-SUPERSECRET-do-not-leak"

    async def boom():
        raise RuntimeError(secret)

    incidents = []
    sched = Scheduler(on_incident=lambda name, n: incidents.append((name, n)))
    sched.register(PeriodicTask(name="t", fn=boom, interval_s=0.01, max_consecutive_failures=2))
    with caplog.at_level("DEBUG"):
        await sched.start()
        await asyncio.sleep(0.06)
        await sched.stop(timeout_s=1.0)
    assert secret not in caplog.text                 # 原始异常文本绝不入日志
    assert incidents and incidents[0][0] == "t"      # 仅 (name, count) 上报
