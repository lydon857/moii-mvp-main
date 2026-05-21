"""[F2 + 5-vip §H] intent_cache APP 硬断言 + Redis namespace 强制单测

5-vip 根因 1：bot8p 容器若漏配 APP=bot8p，老代码 fallback 到 moii，
直接读 moii 的 router cache 跑业务 → 跨 app 路由错乱。

修复：
- 删 `os.getenv("APP", "moii")` 默认值
- 加 init_app(app: str) 显式注册（lifespan 必调）
- 加 _require_init() 在所有 Redis 操作前 assert
- 仅允许 app ∈ {moii, bot8p}

运行：
    cd langgraph-server
    python -m pytest tests/test_intent_cache_app_assert.py -v
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _reset_intent_cache_state():
    """每个测试重置 intent_cache module state"""
    from engine import intent_cache as _ic
    prev_app = _ic._APP_NAME
    prev_kw = _ic._REDIS_KW_KEY
    prev_ts = _ic._REDIS_TS_KEY
    _ic._APP_NAME = None
    _ic._REDIS_KW_KEY = None
    _ic._REDIS_TS_KEY = None
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    yield
    _ic._APP_NAME = prev_app
    _ic._REDIS_KW_KEY = prev_kw
    _ic._REDIS_TS_KEY = prev_ts
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()


# ── init_app: 合法 / 非法 APP ─────────────────────────────


def test_init_app_moii_sets_namespace():
    from engine import intent_cache as _ic
    _ic.init_app("moii")
    assert _ic._APP_NAME == "moii"
    assert _ic._REDIS_KW_KEY == "moii:router:kw_cache"
    assert _ic._REDIS_TS_KEY == "moii:router:kw_ts"


def test_init_app_bot8p_sets_namespace():
    from engine import intent_cache as _ic
    _ic.init_app("bot8p")
    assert _ic._APP_NAME == "bot8p"
    assert _ic._REDIS_KW_KEY == "bot8p:router:kw_cache"
    assert _ic._REDIS_TS_KEY == "bot8p:router:kw_ts"


def test_init_app_rejects_invalid_app():
    """非法 APP 名（拼写错误 / 漏配空串）→ ValueError"""
    from engine import intent_cache as _ic
    with pytest.raises(ValueError, match="非法 APP"):
        _ic.init_app("MOII")  # 大小写不对
    with pytest.raises(ValueError, match="非法 APP"):
        _ic.init_app("")  # 空串
    with pytest.raises(ValueError, match="非法 APP"):
        _ic.init_app("dify")  # 不存在的 app


def test_init_app_rejects_default_moii_fallback():
    """[5-vip 根因 1] 不再 fallback 到 moii — APP 没设就 raise"""
    from engine import intent_cache as _ic
    # 模拟"容器忘配 APP env" 场景：调用方传 None
    with pytest.raises((ValueError, TypeError)):
        _ic.init_app(None)  # type: ignore[arg-type]


# ── _require_init: 未 init 时 lookup/learn/load 应 raise ─


def test_require_init_raises_before_init_app():
    """未调 init_app 时调 _require_init → RuntimeError"""
    from engine import intent_cache as _ic
    with pytest.raises(RuntimeError, match="intent_cache 未初始化"):
        _ic._require_init()


@pytest.mark.asyncio
async def test_load_from_redis_raises_before_init():
    """load_from_redis 在 init_app 前调用 → RuntimeError"""
    from engine import intent_cache as _ic
    with pytest.raises(RuntimeError, match="intent_cache 未初始化"):
        await _ic.load_from_redis()


@pytest.mark.asyncio
async def test_learn_raises_before_init():
    """learn 在 init_app 前调用 → RuntimeError"""
    from engine import intent_cache as _ic
    with pytest.raises(RuntimeError, match="intent_cache 未初始化"):
        await _ic.learn(["test"], "food")


# ── namespace 隔离 sanity check ──────────────────────────


def test_moii_bot8p_namespace_isolated():
    """moii 和 bot8p 用不同 Redis key，**绝对**不会读到对方 cache"""
    from engine import intent_cache as _ic
    _ic.init_app("moii")
    moii_kw = _ic._REDIS_KW_KEY
    moii_ts = _ic._REDIS_TS_KEY
    _ic.init_app("bot8p")
    bot8p_kw = _ic._REDIS_KW_KEY
    bot8p_ts = _ic._REDIS_TS_KEY
    assert moii_kw != bot8p_kw
    assert moii_ts != bot8p_ts
    assert moii_kw.startswith("moii:")
    assert bot8p_kw.startswith("bot8p:")


# ── lookup 不依赖 init_app（纯内存读不调 Redis）──────────


def test_lookup_works_without_init():
    """lookup 是纯内存查找，不调 Redis → 不需 init_app"""
    from engine import intent_cache as _ic
    _ic._mem_cache["薯片"] = "food"
    # 不调 init_app，lookup 仍能 work
    assert _ic.lookup("薯片多少钱") == "food"
    assert _ic.lookup("天气怎么样") is None
