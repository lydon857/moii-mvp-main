"""intent_cache 模块单测 — 含 Redis 失败降级 LRU + 健康检查 + ALERT 日志。

正常路径（Redis 健康）：lookup / learn 内存 dict + Redis 双写。
降级路径（Redis 失败）：learn 写 _pending_persist（TTLCache 1000/5min），状态切 degraded
并打 [ALERT] log；Redis 恢复时自动 flush _pending_persist 回 Redis 并标记健康。
"""

from __future__ import annotations

import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.fixture(autouse=True)
def _reset_intent_cache_state():
    """每个 test 把所有 module-level 状态恢复到 fresh 启动态，防跨测污染。

    [PR2b] 加 init_app("moii") 调用 — PR2b 把 APP fallback 删了，所有 Redis
    操作前要 _require_init 检查。测试 fixture 需要显式注入 APP（lifespan 模拟）。
    """
    from engine import intent_cache as _ic
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    _ic._pending_persist.clear()
    _ic._loaded = False
    _ic._redis_healthy = True
    _ic._health_check_task = None
    # [PR2b / F2] 显式 init_app — 模拟 lifespan 启动期
    _ic.init_app("moii")
    yield
    # 清理测试期间起的 health check task（防泄漏到下一条）
    if _ic._health_check_task is not None and not _ic._health_check_task.done():
        _ic._health_check_task.cancel()
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    _ic._pending_persist.clear()
    _ic._loaded = False
    _ic._redis_healthy = True
    _ic._health_check_task = None
    # 重置 APP（防 testcase 间相互污染）
    _ic._APP_NAME = None
    _ic._REDIS_KW_KEY = None
    _ic._REDIS_TS_KEY = None


def _fake_redis_for_learn():
    """构造 get_redis 替身：pipeline().hset 是 sync，pipeline().execute 是 async。"""
    fake_pipe = MagicMock()
    fake_pipe.hset = MagicMock()
    fake_pipe.execute = AsyncMock(return_value=[])
    fake_redis = AsyncMock()
    fake_redis.pipeline = MagicMock(return_value=fake_pipe)
    fake_redis.hdel = AsyncMock()
    fake_redis.ping = AsyncMock(return_value=True)
    return fake_redis


# ── lookup 基础 ─────────────────────────────────

def test_lookup_empty_cache_returns_none():
    from engine.intent_cache import lookup
    assert lookup("查余额") is None


def test_lookup_substring_match():
    from engine import intent_cache as _ic
    _ic._mem_cache["余额"] = "billing"
    assert _ic.lookup("我还剩多少余额") == "billing"
    assert _ic.lookup("无关查询") is None


def test_lookup_prefers_longer_keyword():
    """按 keyword 长度降序，避免短词误命。"""
    from engine import intent_cache as _ic
    _ic._mem_cache["余"] = "billing"
    _ic._mem_cache["余额套餐"] = "faq"
    assert _ic.lookup("查询余额套餐详情") == "faq"


def test_lookup_does_not_touch_redis():
    """lookup 纯内存：即使 get_redis 抛也不被调用。"""
    from engine import intent_cache as _ic
    _ic._mem_cache["余额"] = "billing"
    bad_get_redis = AsyncMock(side_effect=RuntimeError("redis down"))
    with patch("core.redis_client.get_redis", bad_get_redis):
        assert _ic.lookup("查余额") == "billing"
    bad_get_redis.assert_not_called()


# ── learn 基础 ──────────────────────────────────

async def test_learn_empty_keywords_noop():
    from engine.intent_cache import learn, _mem_cache
    await learn([], "billing")
    assert len(_mem_cache) == 0


async def test_learn_writes_to_mem_and_redis():
    from engine import intent_cache as _ic
    fake_redis = _fake_redis_for_learn()
    with patch("core.redis_client.get_redis", AsyncMock(return_value=fake_redis)):
        await _ic.learn(["套餐", "包夜"], "faq")
    assert _ic._mem_cache["套餐"] == "faq"
    assert _ic._mem_cache["包夜"] == "faq"
    fake_pipe = fake_redis.pipeline.return_value
    assert fake_pipe.hset.call_count == 4  # 每 kw 2 个 hset (kw + ts)
    # 健康路径不动 _pending_persist
    assert len(_ic._pending_persist) == 0
    assert _ic._redis_healthy is True


async def test_learn_filters_short_keywords():
    from engine import intent_cache as _ic
    fake_redis = _fake_redis_for_learn()
    with patch("core.redis_client.get_redis", AsyncMock(return_value=fake_redis)):
        await _ic.learn(["x", "可乐", " "], "food")
    assert "x" not in _ic._mem_cache
    assert " " not in _ic._mem_cache
    assert _ic._mem_cache["可乐"] == "food"


# ── 降级路径：Redis 失败 ────────────────────────

async def test_learn_redis_failure_writes_pending_and_marks_degraded(caplog):
    """Redis 失败（ConnectionError）→ mirror + _pending_persist 都写 + 切 degraded + transition ALERT。

    task 字面要求：mock Redis raise ConnectionError 验证降级。
    """
    from engine import intent_cache as _ic
    bad_get_redis = AsyncMock(side_effect=ConnectionError("redis down"))

    caplog.set_level(logging.ERROR, logger="engine.intent_cache")
    with patch("core.redis_client.get_redis", bad_get_redis):
        await _ic.learn(["套餐", "包夜"], "faq")

    assert _ic._mem_cache.get("套餐") == "faq"
    assert _ic._mem_cache.get("包夜") == "faq"
    assert _ic._pending_persist.get("套餐") == "faq"
    assert _ic._pending_persist.get("包夜") == "faq"
    assert _ic._redis_healthy is False
    alerts = [r for r in caplog.records if "[ALERT][intent_cache]" in r.getMessage() and r.levelno == logging.ERROR]
    assert len(alerts) == 1
    assert "severity=high" in alerts[0].getMessage()
    assert "state=transition" in alerts[0].getMessage()
    assert "healthy=false" in alerts[0].getMessage()


async def test_learn_redis_slow_hang_triggers_timeout_and_degrades():
    """关键防线：Redis hang（retry_on_timeout 累加 9s）→ asyncio.wait_for(1s) 触发
    TimeoutError → 立即 fallback。守护 chat hot path 不被 Redis 长 hang 拖慢。

    没这条 wait_for 包裹，e2e 实测：单次 learn 失败延迟 9s（retry × 3 × 3s）。
    """
    import asyncio as _asyncio
    from engine import intent_cache as _ic

    # 构造 pipe.execute 永远 hang 的 fake redis
    fake_pipe = MagicMock()
    fake_pipe.hset = MagicMock()
    async def hang_forever():
        await _asyncio.sleep(60)
    fake_pipe.execute = hang_forever
    fake_redis = AsyncMock()
    fake_redis.pipeline = MagicMock(return_value=fake_pipe)

    import time as _time
    t0 = _time.monotonic()
    with patch("core.redis_client.get_redis", AsyncMock(return_value=fake_redis)):
        await _ic.learn(["套餐"], "faq")
    elapsed = _time.monotonic() - t0

    # 应在 _REDIS_OP_TIMEOUT (1.0s) 内 fallback，不会真等 60s
    assert elapsed < 2.0, f"wait_for 失效：learn 等了 {elapsed:.2f}s（>2s 说明 timeout 没生效）"
    assert _ic._mem_cache.get("套餐") == "faq"
    assert _ic._pending_persist.get("套餐") == "faq"
    assert _ic._redis_healthy is False


async def test_learn_pipe_execute_failure_also_degrades():
    """pipeline.execute 抛 → 同样进入降级。"""
    from engine import intent_cache as _ic
    fake_pipe = MagicMock()
    fake_pipe.hset = MagicMock()
    fake_pipe.execute = AsyncMock(side_effect=ConnectionError("pipe broken"))
    fake_redis = AsyncMock()
    fake_redis.pipeline = MagicMock(return_value=fake_pipe)

    with patch("core.redis_client.get_redis", AsyncMock(return_value=fake_redis)):
        await _ic.learn(["可乐"], "food")

    assert _ic._mem_cache.get("可乐") == "food"
    assert _ic._pending_persist.get("可乐") == "food"
    assert _ic._redis_healthy is False
    assert _ic.lookup("来一瓶可乐") == "food"


def test_alert_severity_distinguishes_transition_vs_continuous(caplog):
    """task 字面 alert 规则消费契约：跨 healthy→degraded 边界 = severity=high state=transition；
    已 degraded 期间再失败 = severity=medium state=continuous（消费侧按 rate 去抖）。

    注：continuous 现由 health-check loop 的持续 ping 失败产出（learn 已 fail-open 不再每请求
    打状态机，见 P0#2），故直接验状态机函数 `_update_redis_health` 的 severity 分类契约。"""
    from engine import intent_cache as _ic

    caplog.set_level(logging.ERROR, logger="engine.intent_cache")
    _ic._update_redis_health(False, "首次失败")          # healthy → degraded：transition
    _ic._update_redis_health(False, "持续失败 1")        # 已 degraded：continuous
    _ic._update_redis_health(False, "持续失败 2")        # 已 degraded：continuous

    alerts = [r for r in caplog.records if "[ALERT][intent_cache]" in r.getMessage()]
    high = [a for a in alerts
            if "severity=high" in a.getMessage() and "state=transition" in a.getMessage()]
    medium = [a for a in alerts
              if "severity=medium" in a.getMessage() and "state=continuous" in a.getMessage()]
    assert len(high) == 1, "只第 1 次跨越 healthy→degraded 边界"
    assert len(medium) == 2, "后续都是 continuous（severity=medium）"


async def test_degraded_learn_skips_redis_hot_path(caplog):
    """P0#2 修复验证：已知 degraded 时 learn 必须 fail-open —— 不再走 Redis hot path，
    不付 `_REDIS_OP_TIMEOUT`，不触达挂掉的 Redis（避免高流量 stampede / fail-slow）。

    review 字面要求：degraded 状态下连续两次 learn with hanging Redis，第二次不应等待
    timeout，也不应触达 Redis hot path。"""
    import time as _time
    from engine import intent_cache as _ic

    fake_pipe = MagicMock()
    fake_pipe.hset = MagicMock()
    async def hang_forever():
        await asyncio.sleep(60)
    fake_pipe.execute = hang_forever
    fake_redis = AsyncMock()
    fake_redis.pipeline = MagicMock(return_value=fake_pipe)
    get_redis_mock = AsyncMock(return_value=fake_redis)

    caplog.set_level(logging.ERROR, logger="engine.intent_cache")
    with patch("core.redis_client.get_redis", get_redis_mock):
        # 第 1 次：healthy → 试 Redis → hang → wait_for(1s) 截断 → 降级（付 1 次 timeout）
        await _ic.learn(["套餐"], "faq")
        assert _ic._redis_healthy is False
        redis_calls_after_first = get_redis_mock.call_count

        # 第 2 次：已 degraded → 必须 skip Redis，瞬间返回
        t0 = _time.monotonic()
        await _ic.learn(["包夜"], "faq")
        elapsed = _time.monotonic() - t0

    assert elapsed < 0.5, f"degraded learn 仍走 Redis hot path 等了 {elapsed:.2f}s（stampede 未修）"
    # 第 2 次不应再触达 Redis（get_redis 调用数不变）
    assert get_redis_mock.call_count == redis_calls_after_first, "degraded learn 不应触达 Redis"
    # 但 keyword 仍 fail-open 落 pending + 命中
    assert _ic._pending_persist.get("包夜") == "faq"
    assert _ic.lookup("我要包夜") == "faq"
    # 第 2 次 fail-open 不再打 [ALERT]（无 per-request 告警 stampede），仅第 1 次 transition
    alerts = [r for r in caplog.records if "[ALERT][intent_cache]" in r.getMessage()]
    assert len(alerts) == 1, "degraded learn 不应每请求刷告警"


async def test_evict_during_degraded_skips_redis():
    """P0#2 同类：degraded + 满 mirror 触发 _evict 时也 fail-open —— 只做内存淘汰、不碰 Redis
    （否则满 mirror 期间每次 learn 的 _evict hdel 同样付 timeout / stampede）。"""
    from engine import intent_cache as _ic

    _ic._redis_healthy = False
    for i in range(5):                       # 预填到压低后的上限
        _ic._mem_cache[f"old_{i:02d}"] = "faq"
        _ic._mem_ts[f"old_{i:02d}"] = float(i)

    # 任何触达 Redis 的调用都让测试炸（degraded 全程不应碰 Redis）
    boom = AsyncMock(side_effect=AssertionError("degraded 时不应触达 Redis"))
    with patch("engine.intent_cache._MAX_ENTRIES", 5), \
         patch("core.redis_client.get_redis", boom):
        await _ic.learn(["新词xx"], "billing")   # 5+1>5 → 触发 _evict(1)

    boom.assert_not_called()
    # 内存淘汰仍发生（最旧 old_00 被挤掉），新词落 mirror + pending
    assert "old_00" not in _ic._mem_cache
    assert _ic._mem_cache.get("新词xx") == "billing"
    assert _ic._pending_persist.get("新词xx") == "billing"


# ── 降级期 lookup 跨 mirror + pending ─────────────

def test_lookup_uses_pending_when_mirror_lacks_keyword():
    from engine import intent_cache as _ic
    _ic._pending_persist["新词"] = "billing"
    assert _ic.lookup("查询新词信息") == "billing"


def test_lookup_prefers_longer_keyword_across_mirror_and_pending():
    """mirror 短词 + pending 长词 → 长词赢（按长度降序合并）。"""
    from engine import intent_cache as _ic
    _ic._mem_cache["余"] = "billing"
    _ic._pending_persist["余额套餐"] = "faq"
    assert _ic.lookup("查询余额套餐详情") == "faq"


def test_lookup_pending_wins_when_both_have_same_keyword():
    """同 kw 同时在 mirror + pending → 取 pending（更新写入）。"""
    from engine import intent_cache as _ic
    _ic._mem_cache["套餐"] = "billing"
    _ic._pending_persist["套餐"] = "faq"
    assert _ic.lookup("我问套餐") == "faq"


# ── Redis 恢复 + flush（含 race fix）──────────────

async def test_learn_during_degraded_does_not_recover_off_hot_path(caplog):
    """P0#2 取舍：degraded 期 learn 不再 own recovery（recovery 全权交给 health-check loop）。

    先降级写 2 条 pending；之后即便 Redis 实际已恢复，learn 也**只往 pending 追加、不触发
    flush、不切 healthy**（fail-open 不碰 Redis hot path）。恢复留给 health-check（另测覆盖）。"""
    from engine import intent_cache as _ic

    bad_get_redis = AsyncMock(side_effect=ConnectionError("redis down"))
    with patch("core.redis_client.get_redis", bad_get_redis):
        await _ic.learn(["套餐", "包夜"], "faq")
    assert _ic._redis_healthy is False
    assert len(_ic._pending_persist) == 2

    caplog.clear()
    caplog.set_level(logging.ERROR, logger="engine.intent_cache")
    good_redis = _fake_redis_for_learn()
    with patch("core.redis_client.get_redis", AsyncMock(return_value=good_redis)):
        await _ic.learn(["可乐"], "food")

    # 仍 degraded（learn 不在 request 路径上做 recovery）；pending 追加到 3
    assert _ic._redis_healthy is False
    assert len(_ic._pending_persist) == 3
    assert _ic._pending_persist.get("可乐") == "food"
    # 既然 fail-open，根本没碰 Redis，更不会有 transition healthy=true
    good_redis.pipeline.assert_not_called()
    recovered = [r for r in caplog.records
                 if "state=transition" in r.getMessage() and "healthy=true" in r.getMessage()]
    assert len(recovered) == 0


async def test_recovery_flush_failure_keeps_degraded(caplog):
    """health-check ping 通触发 recover，但 flush（pipe.execute）又挂 → 保持 degraded，
    pending 完整保留，打 recovery-failed ALERT。"""
    from engine import intent_cache as _ic

    _ic._redis_healthy = False
    _ic._pending_persist["套餐"] = "faq"

    fake_pipe = MagicMock()
    fake_pipe.hset = MagicMock()
    fake_pipe.execute = AsyncMock(side_effect=ConnectionError("flush broke"))
    fake_redis = AsyncMock()
    fake_redis.pipeline = MagicMock(return_value=fake_pipe)
    fake_redis.ping = AsyncMock(return_value=True)   # ping 通 → 触发 _try_recover

    caplog.set_level(logging.ERROR, logger="engine.intent_cache")
    with patch("engine.intent_cache._HEALTH_CHECK_INTERVAL", 0.01), \
         patch("core.redis_client.get_redis", AsyncMock(return_value=fake_redis)):
        await _ic.start_health_check()
        await asyncio.sleep(0.05)
        await _ic.stop_health_check()

    assert _ic._redis_healthy is False
    assert _ic._pending_persist.get("套餐") == "faq"   # 未丢
    flush_errs = [r for r in caplog.records if "state=recovery-failed" in r.getMessage()]
    assert len(flush_errs) >= 1


async def test_recovery_flushes_concurrent_write_then_marks_healthy():
    """P0#1 修复：_try_recover await pipe.execute 期间并发写入 pending 的新 kw —— 既不能丢，
    也不能在 pending 残留时就标 healthy。正确行为：循环 flush 把并发新词也刷掉 → pending
    清空 → 才切 healthy（不变式 healthy ⇒ pending 空）。

    隔离 learn 路径，直接调 _try_recover：mock pipe.execute 在第 1 轮 await 体内注入一次
    "并发新词"（模拟 await 让权期间别的 task 走 learn-degraded 路径写 pending）。
    """
    from engine import intent_cache as _ic

    _ic._redis_healthy = False
    _ic._pending_persist["老词"] = "faq"

    injected = {"done": False}
    async def race_execute():
        # 仅在第 1 轮 flush 的 await 让权期间注入一次并发新词（不在第 1 轮 snapshot 内）
        if not injected["done"]:
            injected["done"] = True
            _ic._pending_persist["并发新词"] = "billing"
        return []

    fake_pipe = MagicMock()
    fake_pipe.hset = MagicMock()
    fake_pipe.execute = race_execute
    fake_redis = AsyncMock()
    fake_redis.pipeline = MagicMock(return_value=fake_pipe)

    await _ic._try_recover(fake_redis, trigger="test-race")

    # 老词（第 1 轮）+ 并发新词（第 2 轮补刷）都已 flush + 同步到 mirror，pending 清空
    assert _ic._mem_cache.get("老词") == "faq"
    assert _ic._mem_cache.get("并发新词") == "billing", "并发新词被丢失（未在后续轮补刷）"
    # 不变式：healthy ⇒ pending_size == 0（修复前 bug 是 healthy 但 pending 残留并发新词）
    assert _ic._redis_healthy is True
    assert _ic.pending_size() == 0


async def test_recovery_keeps_degraded_when_pending_never_drains(caplog):
    """P0#1 不变式硬约束：pending 残留时**绝不**标 healthy。

    构造每轮 flush 期间都注入全新 kw（模拟 Redis 挂期间持续高并发写），_try_recover 跑满
    _RECOVER_MAX_ROUNDS 仍非空 → 必须保持 degraded（healthy=False），等下次健康检查续刷。
    防回归到"flush 一轮就无条件标 healthy、残留永不再 flush 静默丢失"的旧 bug。"""
    from engine import intent_cache as _ic

    _ic._redis_healthy = False
    _ic._pending_persist["老词"] = "faq"

    counter = {"n": 0}
    async def race_execute():
        counter["n"] += 1
        _ic._pending_persist[f"并发_{counter['n']:03d}"] = "billing"   # 每轮注入全新 kw
        return []

    fake_pipe = MagicMock()
    fake_pipe.hset = MagicMock()
    fake_pipe.execute = race_execute
    fake_redis = AsyncMock()
    fake_redis.pipeline = MagicMock(return_value=fake_pipe)

    caplog.set_level(logging.WARNING, logger="engine.intent_cache")
    await _ic._try_recover(fake_redis, trigger="test-stampede")

    # 持续注入 → pending 永不空 → 保持 degraded（绝不在残留时标 healthy）
    assert _ic._redis_healthy is False
    assert _ic.pending_size() > 0
    # flush 轮数受 _RECOVER_MAX_ROUNDS 约束，不死循环
    assert counter["n"] == _ic._RECOVER_MAX_ROUNDS


# ── pending overflow（cachetools LRU 自动淘汰）────

async def test_pending_overflow_does_not_raise_and_lookup_works():
    """pending 满 _PENDING_LRU_MAX 时 cachetools LRU 自动淘汰最旧，不抛。"""
    from engine import intent_cache as _ic
    bad_get_redis = AsyncMock(side_effect=ConnectionError("redis down"))

    # 压低上限到 5 触发频繁淘汰
    with patch("engine.intent_cache._PENDING_LRU_MAX", 5), \
         patch("core.redis_client.get_redis", bad_get_redis):
        from cachetools import TTLCache
        # 用压低后的上限重建（patch 模块常量不影响已建对象）
        original = _ic._pending_persist
        _ic._pending_persist = TTLCache(maxsize=5, ttl=300)
        try:
            for i in range(8):
                await _ic.learn([f"kw_{i:02d}"], "faq")
            assert len(_ic._pending_persist) <= 5
            # 最近写入的 kw 仍能 lookup 命中
            assert _ic.lookup("我问 kw_07") == "faq"
        finally:
            _ic._pending_persist = original


# ── load_from_redis 失败 ───────────────────────

async def test_load_from_redis_failure_marks_degraded_and_empty():
    """load 失败 → 空 mirror + 切 degraded（等健康检查 / 下次 learn 恢复）。"""
    from engine import intent_cache as _ic
    bad_get_redis = AsyncMock(side_effect=ConnectionError("redis down at boot"))
    with patch("core.redis_client.get_redis", bad_get_redis):
        n = await _ic.load_from_redis()
    assert n == 0
    assert _ic._loaded is True
    assert _ic._redis_healthy is False
    assert _ic.lookup("anything") is None


# ── 健康检查后台 task ──────────────────────────

async def test_health_check_ping_hang_triggers_timeout_and_marks_degraded():
    """sanity：health-check 路径的 wait_for(1s) 工作，ping hang 不会让 task 卡 9s。

    跟 learn 路径走同一 wait_for 机制，但分支独立，单独验。
    """
    import time as _time
    from engine import intent_cache as _ic

    bad_redis = AsyncMock()
    async def hang_ping():
        await asyncio.sleep(60)
    bad_redis.ping = hang_ping

    t0 = _time.monotonic()
    with patch("engine.intent_cache._HEALTH_CHECK_INTERVAL", 0.01), \
         patch("core.redis_client.get_redis", AsyncMock(return_value=bad_redis)):
        await _ic.start_health_check()
        # 等 ~2s 让循环跑 1+ 次（其中 ping wait_for 1s 触发）
        await asyncio.sleep(2.0)
        await _ic.stop_health_check()
    elapsed = _time.monotonic() - t0

    # 单次 ping hang 应被 1s 截断；2s 等待下应已切 degraded
    assert _ic._redis_healthy is False, "ping hang 后应切 degraded"
    assert elapsed < 4.0, f"health-check wait_for 失效：跑了 {elapsed:.2f}s"


async def test_health_check_ping_failure_marks_degraded():
    """healthy → ping 失败 → 切 degraded + ALERT。"""
    from engine import intent_cache as _ic
    bad_redis = AsyncMock()
    bad_redis.ping = AsyncMock(side_effect=ConnectionError("ping fail"))

    with patch("engine.intent_cache._HEALTH_CHECK_INTERVAL", 0.01), \
         patch("core.redis_client.get_redis", AsyncMock(return_value=bad_redis)):
        await _ic.start_health_check()
        await asyncio.sleep(0.05)
        await _ic.stop_health_check()

    assert _ic._redis_healthy is False


async def test_health_check_continuous_failure_emits_medium_alert(caplog):
    """P0#2 后 `continuous`(medium) 告警的**唯一生产者**是 health-check loop（learn 已 fail-open
    不再每请求打状态机）。验证真实产出路径：持续 ping 失败 → 第 1 次 transition(high)，
    后续都是 continuous(medium)。锁住告警消费侧（陈洪印 5/27 规则）契约不被回归。"""
    from engine import intent_cache as _ic
    bad_redis = AsyncMock()
    bad_redis.ping = AsyncMock(side_effect=ConnectionError("ping fail"))

    caplog.set_level(logging.ERROR, logger="engine.intent_cache")
    with patch("engine.intent_cache._HEALTH_CHECK_INTERVAL", 0.01), \
         patch("core.redis_client.get_redis", AsyncMock(return_value=bad_redis)):
        await _ic.start_health_check()
        await asyncio.sleep(0.08)        # 多跑几轮，确保有 transition + 至少 1 次 continuous
        await _ic.stop_health_check()

    alerts = [r for r in caplog.records if "[ALERT][intent_cache]" in r.getMessage()]
    high = [a for a in alerts if "severity=high" in a.getMessage()
            and "state=transition" in a.getMessage() and "healthy=false" in a.getMessage()]
    medium = [a for a in alerts if "severity=medium" in a.getMessage()
              and "state=continuous" in a.getMessage()]
    assert len(high) == 1, "只第 1 次 ping 失败跨 healthy→degraded 边界（transition/high）"
    assert len(medium) >= 1, "后续 ping 失败应由 loop 产 continuous(medium)"


async def test_health_check_recovers_pending_to_redis():
    """degraded → ping 通 → flush pending 到 Redis + 切 healthy。"""
    from engine import intent_cache as _ic
    _ic._redis_healthy = False
    _ic._pending_persist["套餐"] = "faq"

    good_redis = _fake_redis_for_learn()
    with patch("engine.intent_cache._HEALTH_CHECK_INTERVAL", 0.01), \
         patch("core.redis_client.get_redis", AsyncMock(return_value=good_redis)):
        await _ic.start_health_check()
        await asyncio.sleep(0.05)
        await _ic.stop_health_check()

    assert _ic._redis_healthy is True
    assert len(_ic._pending_persist) == 0
    assert _ic._mem_cache.get("套餐") == "faq"


async def test_start_health_check_is_idempotent():
    from engine import intent_cache as _ic
    with patch("engine.intent_cache._HEALTH_CHECK_INTERVAL", 60), \
         patch("core.redis_client.get_redis", AsyncMock(return_value=_fake_redis_for_learn())):
        t1 = await _ic.start_health_check()
        t2 = await _ic.start_health_check()
        assert t1 is t2
        await _ic.stop_health_check()


async def test_stop_health_check_is_idempotent():
    from engine import intent_cache as _ic
    await _ic.stop_health_check()
    await _ic.stop_health_check()


# ── 并发 baseline（async 单线程 dict / TTLCache 安全）──

async def test_concurrent_learn_lookup_no_exceptions():
    """100 个并发 learn + sync lookup 交错不抛。"""
    from engine import intent_cache as _ic
    fake_redis = _fake_redis_for_learn()

    async def do_learn(i: int) -> None:
        await _ic.learn([f"kw{i:03d}word"], "billing" if i % 2 else "food")

    def do_lookup(i: int) -> str | None:
        return _ic.lookup(f"some query containing kw{i:03d}word here")

    with patch("core.redis_client.get_redis", AsyncMock(return_value=fake_redis)):
        await asyncio.gather(*[do_learn(i) for i in range(100)])
        for i in range(100):
            assert do_lookup(i) in ("billing", "food")
    assert len(_ic._mem_cache) == 100


async def test_concurrent_learn_in_degraded_no_exceptions():
    """降级期间 50 并发 learn 写 pending，不抛 + 全部入 pending。"""
    from engine import intent_cache as _ic
    bad_get_redis = AsyncMock(side_effect=ConnectionError("redis down"))

    with patch("core.redis_client.get_redis", bad_get_redis):
        await asyncio.gather(*[
            _ic.learn([f"d_kw_{i:03d}"], "billing") for i in range(50)
        ])

    assert _ic._redis_healthy is False
    # 至少应有 50 条进 pending（cachetools 默认 1000 cap > 50，不淘汰）
    assert len(_ic._pending_persist) == 50
    # 全部 50 条也在 mirror
    assert len(_ic._mem_cache) == 50


async def test_concurrent_learn_and_evict():
    """mirror 满 _MAX_ENTRIES 触发 _evict，并发下不抛 KeyError。"""
    from engine import intent_cache as _ic
    fake_redis = _fake_redis_for_learn()
    with patch("engine.intent_cache._MAX_ENTRIES", 50), \
         patch("core.redis_client.get_redis", AsyncMock(return_value=fake_redis)):
        await asyncio.gather(*[
            _ic.learn([f"keyword_{i:03d}_xx"], "faq") for i in range(60)
        ])
    assert len(_ic._mem_cache) <= 60


# ── public 观测 API ──────────────────────────

async def test_size_helpers_reflect_state():
    from engine import intent_cache as _ic
    assert _ic.cache_size() == 0
    assert _ic.pending_size() == 0
    assert _ic.is_redis_healthy() is True
    _ic._mem_cache["套餐"] = "faq"
    _ic._pending_persist["可乐"] = "food"
    _ic._redis_healthy = False
    assert _ic.cache_size() == 1
    assert _ic.pending_size() == 1
    assert _ic.is_redis_healthy() is False


# ── init_app 切 app 时清空内存镜像（PR142 review #2 P1.2）──

def test_init_app_switch_clears_mem_caches_and_resets_loaded():
    """同一进程 init_app("moii") → init_app("bot8p") 必须清空 moii 残留：
    _mem_cache / _mem_ts / _pending_persist 都空，_loaded 重置为 False。
    否则跨 app cache 残留破坏 namespace 隔离目标。"""
    from engine import intent_cache as _ic
    _ic.init_app("moii")
    _ic._mem_cache["薯片"] = "food"
    _ic._mem_ts["薯片"] = 1234567890.0
    _ic._pending_persist["可乐"] = "food"
    _ic._loaded = True

    _ic.init_app("bot8p")

    assert _ic._mem_cache == {}, "切 app 后 _mem_cache 必须清空"
    assert _ic._mem_ts == {}, "切 app 后 _mem_ts 必须清空"
    assert len(_ic._pending_persist) == 0, "切 app 后 _pending_persist 必须清空"
    assert _ic._loaded is False, "切 app 后 _loaded 必须重置"
    assert _ic._REDIS_KW_KEY == "bot8p:router:kw_cache"
