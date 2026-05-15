"""bot8p 和 moii 共享 Redis 时，intent_cache key 必须按 APP 隔离。

风险背景：
- 两个 app 进程共享同一个 Redis (REDIS_INTENT_DB=2)。
- moii 跑顾客端，会学到 "薯片"→food / "可乐"→food 等词。
- bot8p 跑店长端，根本没有 food 意图。如果两边共用同一个 Hash，
  bot8p 的 router 会把 "薯片库存" 误判成 food → BusinessError。

设计：intent_cache 用 `f"{APP}:router:kw_cache"` 做 namespace，
APP 由 env 决定，所以同一份 Redis 中两边互不可见。

本套测试验证：
1. 不同 APP env 下的模块常量真的不同（防 hardcode 漏写）。
2. 用一个 in-memory FakeRedis 模拟两个 app 共享后端：
   - moii 写入的关键词不会污染 bot8p 的 lookup。
   - bot8p 写入的关键词不会污染 moii 的 lookup。
"""

from __future__ import annotations

import importlib
from unittest.mock import AsyncMock, patch

import pytest


# ── 1. 静态校验：不同 APP 产出不同的 Redis key 前缀 ────────


class TestRedisKeyPrefix:
    def test_moii_prefix(self, monkeypatch):
        monkeypatch.setenv("APP", "moii")
        import engine.intent_cache as ic
        importlib.reload(ic)
        try:
            assert ic._REDIS_KW_KEY == "moii:router:kw_cache"
            assert ic._REDIS_TS_KEY == "moii:router:kw_ts"
        finally:
            # 还原成默认 moii，防止污染其他测试
            monkeypatch.setenv("APP", "moii")
            importlib.reload(ic)

    def test_bot8p_prefix(self, monkeypatch):
        monkeypatch.setenv("APP", "bot8p")
        import engine.intent_cache as ic
        importlib.reload(ic)
        try:
            assert ic._REDIS_KW_KEY == "bot8p:router:kw_cache"
            assert ic._REDIS_TS_KEY == "bot8p:router:kw_ts"
            assert ic._REDIS_KW_KEY != "moii:router:kw_cache"
        finally:
            monkeypatch.setenv("APP", "moii")
            importlib.reload(ic)

    def test_default_falls_back_to_moii(self, monkeypatch):
        monkeypatch.delenv("APP", raising=False)
        import engine.intent_cache as ic
        importlib.reload(ic)
        try:
            # APP 未设置时默认 moii，避免裸 prefix 污染
            assert ic._REDIS_KW_KEY.startswith("moii:")
        finally:
            monkeypatch.setenv("APP", "moii")
            importlib.reload(ic)


# ── 2. 共享 Redis 后端的 FakeRedis ───────────────────────────


class _FakePipeline:
    def __init__(self, store: dict[str, dict[str, str]]) -> None:
        self._store = store
        self._ops: list[tuple[str, str, str, str]] = []

    def hset(self, key, field, value):
        self._ops.append(("hset", key, field, value))

    async def execute(self):
        for op, key, field, value in self._ops:
            if op == "hset":
                self._store.setdefault(key, {})[field] = value
        self._ops.clear()


class FakeRedis:
    """模拟一个被 bot8p / moii 同时连接的 Redis。"""

    def __init__(self) -> None:
        self.store: dict[str, dict[str, str]] = {}

    async def hgetall(self, key):
        return dict(self.store.get(key, {}))

    async def hdel(self, key, *fields):
        bucket = self.store.get(key, {})
        for f in fields:
            bucket.pop(f, None)

    def pipeline(self):
        return _FakePipeline(self.store)


# ── 3. 端到端：moii 学的词不应在 bot8p lookup 命中 ──────────


class TestCrossAppIsolation:
    @pytest.fixture
    def shared_redis(self):
        return FakeRedis()

    async def _learn_under_app(
        self, app_name: str, kws: list[str], intent: str, shared: FakeRedis,
    ) -> None:
        """切到指定 APP env，重新加载 intent_cache，写入 keywords。"""
        with patch.dict("os.environ", {"APP": app_name}):
            import engine.intent_cache as ic
            importlib.reload(ic)
            ic._mem_cache.clear()
            ic._mem_ts.clear()
            ic._loaded = True
            with patch(
                "core.redis_client.get_redis", AsyncMock(return_value=shared),
            ):
                await ic.learn(kws, intent)

    async def _lookup_under_app(
        self, app_name: str, query: str, shared: FakeRedis,
    ) -> str | None:
        """切到指定 APP env，从 Redis 加载缓存后做 lookup。"""
        with patch.dict("os.environ", {"APP": app_name}):
            import engine.intent_cache as ic
            importlib.reload(ic)
            ic._mem_cache.clear()
            ic._mem_ts.clear()
            ic._loaded = False
            with patch(
                "core.redis_client.get_redis", AsyncMock(return_value=shared),
            ):
                await ic.load_from_redis()
                return ic.lookup(query)

    async def test_moii_food_keyword_not_visible_to_bot8p(self, shared_redis):
        """moii 学的 "薯片"→food 不能进 bot8p 的 cache。"""
        await self._learn_under_app(
            "moii", ["薯片", "可乐", "泡面"], "food", shared_redis,
        )

        # 直接看后端：moii 的 hash 有数据
        assert "moii:router:kw_cache" in shared_redis.store
        assert "薯片" in shared_redis.store["moii:router:kw_cache"]

        # bot8p 的 hash 应该完全独立（不存在或为空）
        bot8p_bucket = shared_redis.store.get("bot8p:router:kw_cache", {})
        assert "薯片" not in bot8p_bucket

        # bot8p lookup "薯片库存还有多少" → None（隔离生效）
        result = await self._lookup_under_app(
            "bot8p", "薯片库存还有多少", shared_redis,
        )
        assert result is None, (
            f"bot8p 不应命中 moii 学到的 food 关键词，但 lookup 返回了 {result!r}"
        )

    async def test_bot8p_knowledge_keyword_not_visible_to_moii(self, shared_redis):
        """反向：bot8p 学的 "团购核销"→knowledge 也不能进 moii 的 cache。"""
        await self._learn_under_app(
            "bot8p", ["团购核销", "故障排查"], "knowledge", shared_redis,
        )

        assert "团购核销" in shared_redis.store["bot8p:router:kw_cache"]
        moii_bucket = shared_redis.store.get("moii:router:kw_cache", {})
        assert "团购核销" not in moii_bucket

        result = await self._lookup_under_app(
            "moii", "团购核销怎么做", shared_redis,
        )
        assert result is None

    async def test_same_keyword_can_have_different_intent_per_app(
        self, shared_redis,
    ):
        """同一关键词在两个 app 下含义不同：moii 「会员」→billing,
        bot8p 「会员」→member_query，互不污染。"""
        await self._learn_under_app("moii", ["会员"], "billing", shared_redis)
        await self._learn_under_app(
            "bot8p", ["会员"], "member_query", shared_redis,
        )

        moii_intent = await self._lookup_under_app(
            "moii", "我的会员还有多久过期", shared_redis,
        )
        bot8p_intent = await self._lookup_under_app(
            "bot8p", "本月会员等级分布", shared_redis,
        )

        assert moii_intent == "billing"
        assert bot8p_intent == "member_query"


# ── 4. 测试结束后还原 APP=moii，防止污染其它测试 ────────────


@pytest.fixture(autouse=True)
def _restore_intent_cache_module(monkeypatch):
    yield
    monkeypatch.setenv("APP", "moii")
    import engine.intent_cache as ic
    importlib.reload(ic)
    ic._mem_cache.clear()
    ic._mem_ts.clear()
    ic._loaded = False
