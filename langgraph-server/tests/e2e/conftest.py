"""e2e 验收测试 — 真 HTTP /v1/chat-messages → 真 PG/Redis；stub LLM + respx 上游。

设施（本地默认；CI 由 workflow override env）：
  PG    = 正式库 moii-db-postgres  127.0.0.1:5433 / db=moii   （DB_PASSWORD 必须外部提供，不入库）
  Redis = 隔离 test-redis          127.0.0.1:63799
  上游 8圈 = respx 模拟（连不到，统一指向 http://upstream.test；含 auth/goods/user/memory/billing）

跑法：
  DB_PASSWORD=<正式库密码> .venv/bin/python -m pytest tests/e2e -q
未设 DB_PASSWORD → 整套 skip（CI 注入临时库密码）。
"""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

# ── 非密默认（必须在 import core.config 之前 setdefault）──
_REPO = Path(__file__).resolve().parent.parent.parent
_DEFAULTS = {
    "DB_HOST": "127.0.0.1", "DB_PORT": "5433", "DB_USER": "postgres", "DB_NAME": "moii",
    "REDIS_HOST": "127.0.0.1", "REDIS_PORT": "63799", "REDIS_INTENT_DB": "2", "REDIS_PASSWORD": "",
    "MENU_API_URL": "http://upstream.test", "BILLING_API_URL": "http://upstream.test",
    "USER_API_URL": "http://upstream.test", "MEMORY_API_URL": "http://upstream.test",
    "MAINTENANCE_API_URL": "http://upstream.test",
    "LANGGRAPH_API_TOKEN": "e2e-test-token",
    # food/billing 工具门槛：没它工具直接业务限制；payload site_id 须等于它（validate_site_id）
    "UPSTREAM_AUTH_USERNAME": "e2e", "UPSTREAM_AUTH_PASSWORD": "e2e-pass",
    "SKILLS_DIR": str(_REPO / "apps" / "moii" / "skills"),
    # care 主动关怀(S2/S3)：加速重检 + buffer 把 delay 夹到下限(=recheck≈1s)，同 CI test.yml
    "CARE_ENABLED": "true",
    "CARE_RECHECK_INTERVAL_MINUTES": "0.0167",
    "CARE_BUFFER_MINUTES": "99999",
}
for _k, _v in _DEFAULTS.items():
    os.environ.setdefault(_k, _v)

import httpx          # noqa: E402
import pytest         # noqa: E402
import respx          # noqa: E402

import apps.moii.tools  # noqa: E402,F401  触发 @register_tool（S3 care 直接调 execute_tool，不经 app 启动）

E2E_TOKEN = os.environ["LANGGRAPH_API_TOKEN"]
SITE_ID = os.environ["UPSTREAM_AUTH_USERNAME"]
_UP = os.environ["MENU_API_URL"]   # 所有上游同指向


# ── 没 DB_PASSWORD 就跳过整套 ──
@pytest.fixture(autouse=True)
def _require_db_password():
    if not os.getenv("DB_PASSWORD"):
        pytest.skip("e2e 需要 DB_PASSWORD（正式库密码）：DB_PASSWORD=xxx pytest tests/e2e")


# ── 每测试 e2e 标记 reruns=2（验收风险项：e2e 慢易 flaky，给 retry）+ 60s 挂死兜底 ──
def pytest_collection_modifyitems(items):
    for item in items:
        item.add_marker(pytest.mark.flaky(reruns=2, reruns_delay=1))
        # method="thread"：signal 默认法对 asyncio await 挂死无效，必须 thread 才能杀掉卡在
        # DB/Redis await 的 case（不依赖命令行 --timeout-method）
        item.add_marker(pytest.mark.timeout(60, method="thread"))


# ── 每测试重置 asyncpg/redis/intent_cache 单例 + cooldown（防跨测污染 → flaky）──
@pytest.fixture(autouse=True)
async def _reset_singletons():
    import core.db_pool
    import core.redis_client
    import engine.intent_cache as ic
    core.db_pool._pool = None
    core.redis_client._pool = None
    # [F2/#142] intent_cache 现在要求 lifespan 先 init_app(APP)，否则 load_from_redis/learn 抛
    # RuntimeError。ASGITransport 不跑 lifespan，故测试显式 init。init_app 同时清
    # _mem_cache/_mem_ts/_pending_persist/_loaded + 设 namespaced redis key
    # （顺带满足"跨测重置 intent_cache 防路由污染"）。
    ic.init_app("moii")
    try:
        import engine.nodes.router as _r
        _r._seed_loaded = False
    except Exception:
        pass
    # tool_registry 结果缓存（food.categories 空 args 缓存 300s，跨 case 命中 → 顺序敏感/假绿）
    try:
        import engine.tool_registry as _tr
        _tr._tool_cache.clear()
        _tr._cache_tool_index.clear()
    except Exception:
        pass
    # decision_engine 内存 cooldown（否则 S3 低余额提醒可能被冷却抑制 → flaky）
    try:
        import engine.decision_engine as _de
        for _c in ("_cooldown_cache", "_master_cooldown_cache", "_session_count_cache"):
            cache = getattr(_de, _c, None)
            if cache is not None:
                cache.clear()
    except Exception:
        pass
    yield
    # teardown：清 intent_cache 的 Redis keys（防跨 run 残留）+ 清 e2e 写进正式库的残留
    try:
        r = await core.redis_client.get_redis()
        await r.delete(ic._REDIS_KW_KEY, ic._REDIS_TS_KEY)
        # multi_policy 选择缓存（mp:policy:{paper_id}:{qhash}，24h TTL）→ 防 S1 跨 run 黏住
        pkeys = await r.keys("mp:policy:*")
        if pkeys:
            await r.delete(*pkeys)
    except Exception:
        pass
    # drain fire-and-forget 持久化 task（langgraph_sessions/distill_log/memory flush），
    # 否则它们可能在 cleanup 之后才 INSERT → 残留 / 竞态（F3）
    try:
        import asyncio as _aio
        import apps.moii.dify_compat as _dc
        pending = [t for t in list(_dc._background_tasks) if not t.done()]
        if pending:
            await _aio.gather(*pending, return_exceptions=True)
    except Exception:
        pass
    # 清 e2e 写进正式库的残留：
    #  - 有 site_id 的表按 site_id 清；
    #  - memory 三表按 e2e paper_id 前缀兜底清（S2/S3 等没用 cleanup_paper 的 case，
    #    或将来 memory.save_action 被实现后可能写入 → 防累积进正式库）。
    try:
        pool = await core.db_pool.get_pool()
        async with pool.acquire() as c:
            for _tbl in ("unresolved_questions", "langgraph_sessions", "distill_log"):
                await c.execute(f"DELETE FROM {_tbl} WHERE site_id=$1", SITE_ID)
            # FK 安全顺序：子表先删（conversation_messages→user_sessions；user_profiles/sessions→users）。
            # 兜底 auto-extract case seed 的身份/会话表（用例 finally 已清，这里防 timeout 杀测时漏清）。
            for _tbl in ("memory_facts", "memory_fact_log", "memory_profiles",
                         "conversation_messages", "user_sessions", "user_profiles", "users"):
                await c.execute(
                    f"DELETE FROM {_tbl} WHERE paper_id LIKE 'E2E\\_%' OR paper_id LIKE 'CARD\\_E2E%'"
                )
    except Exception:
        pass
    try:
        await core.redis_client.close_redis()
    except Exception:
        pass
    ic._mem_cache.clear()
    ic._mem_ts.clear()
    ic._loaded = False
    try:
        if core.db_pool._pool and not core.db_pool._pool._closed:
            await core.db_pool._pool.close()
    except Exception:
        pass
    core.db_pool._pool = None
    core.redis_client._pool = None


# ── stub LLM：队列式 + ReAct JSON 协议 ──
# ReAct 协议(apps/moii/agents/base.py)：
#   最终答案 {"thought":"..","action":"final_answer","answer":".."}
#   调工具   {"thought":"..","action":"tool_call","tool":"<名>","args":{..}}
# 各 node 都 from core.llm import get_llm，须逐个 patch。
class FakeLLM:
    def __init__(self) -> None:
        self.router_default = '{"intent":"clarify","confidence":0.3,"keywords":[]}'
        # 队列耗尽时返回什么：默认 clarify（适合 router/intake）；skill agent 实例由
        # fake_llm fixture 改成安全 final_answer，避免某 case 多调一轮时把 clarify
        # 当非法 action 走进 nudge 死循环。
        self._default = self.router_default
        self._queue: list[str] = []
        self.calls: list = []          # 记录每次收到的 messages（S4 闭环验偏好流入 prompt）
        self.latency: float = 0.0      # ainvoke 返回前 sleep（SSE 测试模拟 LLM 出整段答案的耗时）
        self.ainvoke = self._ainvoke  # langchain Runnable.ainvoke

    def queue(self, contents: list[str]) -> None:
        self._queue = list(contents)

    def set_final_answer(self, text: str) -> None:
        self._queue = ['{"thought":"","action":"final_answer","answer":%s}' % _json_str(text)]

    def set_tool_then_answer(self, tool: str, args: dict, answer: str) -> None:
        import json as _j
        self._queue = [
            _j.dumps({"thought": "", "action": "tool_call", "tool": tool, "args": args}, ensure_ascii=False),
            _j.dumps({"thought": "", "action": "final_answer", "answer": answer}, ensure_ascii=False),
        ]

    async def _ainvoke(self, messages=None, *a, **k):
        self.calls.append(messages)
        if self.latency:
            import asyncio as _aio
            await _aio.sleep(self.latency)
        content = self._queue.pop(0) if self._queue else self._default
        return SimpleNamespace(content=content)


def _json_str(s: str) -> str:
    import json as _j
    return _j.dumps(s, ensure_ascii=False)


@pytest.fixture
def fake_llm():
    # 队列只给 skill agent（apps.moii.agents.base）；router/intake/dispatcher/... 用独立默认 fake，
    # 否则 intake.classify_implicit 等会先消费掉队列里给 skill agent 的 tool_call。
    skill = FakeLLM()             # 有队列，tests 配它
    # skill agent 队列耗尽时返安全 final_answer（而非 clarify），防多调一轮死循环
    skill._default = '{"thought":"","action":"final_answer","answer":"好的~"}'
    other = FakeLLM()             # 空队列 → 永远返 router_default(clarify)，不碰队列

    # post_process 的 LLM 润色：无法用 stub 有意义地测（要真模型），不 stub 会打 ollama
    # （respx 当前虽兜底拦截，但本机有 ollama 时易 flaky）。让它抛错 → 走 post_process
    # 的优雅降级（模板拼接），确定且不依赖网络。
    class _RaiseLLM:
        async def ainvoke(self, *a, **k):
            raise RuntimeError("e2e: polish LLM disabled")

    async def _skill_get(*a, **k):
        return skill

    async def _other_get(*a, **k):
        return other

    async def _raise_get(*a, **k):
        return _RaiseLLM()

    import core.llm
    import engine.nodes.router as r
    import engine.nodes.dispatcher as d
    import engine.nodes.aggregator as a
    import engine.nodes.responder as rsp
    import engine.nodes.intake as ik
    import engine.reverse_training_llm as rtl   # 隐式偏好分类，不 stub 会打 ollama
    import engine.post_process as pp            # LLM 润色
    import apps.moii.agents.base as ab
    ps = [patch.object(ab, "get_llm", _skill_get)]
    ps += [patch.object(m, "get_llm", _other_get)
           for m in (core.llm, r, d, a, rsp, ik, rtl) if hasattr(m, "get_llm")]
    if hasattr(pp, "get_llm"):
        ps.append(patch.object(pp, "get_llm", _raise_get))
    for p in ps:
        p.start()
    yield skill
    for p in ps:
        p.stop()


# ── respx 上游模拟（auth/goods/user/memory/billing + catch-all），可 per-case 配置 ──
class Upstream:
    """测试可调:菜单 / 余额 / facts。"""
    def __init__(self) -> None:
        # sale_price 是带"元"的字符串（护栏 _PRICE_PATTERN 从字符串抽价格 token；真 food.list 同此形）
        self.goods = [
            {"id": 1, "goods_name": "可乐", "sale_price": "3元", "category_id": 1, "stock": 99},
            {"id": 2, "goods_name": "薯片", "sale_price": "5元", "category_id": 2, "stock": 99},
        ]
        self.categories = [{"id": 1, "name": "饮品"}, {"id": 2, "name": "零食"}]
        self.balance = 5000          # care FIRE_THRESHOLD=25 元 / reply_enhancer 阈值
        # S3 care 主动关怀：billing.session(queryClientUser)返回的上机用户
        self.care_paper_id = "CARD_CARE"
        self.care_online_status = 1  # 1=上机 2=挂机（都消耗）→ care 会嗅探；0=下机 → 退出
        # 注：用户画像 facts 由 memory.get **直查本地 PG**（非上游），故 S1 用 DB-seed
        # 制造画像，不在这里配 respx。


@pytest.fixture
def mock_upstream():
    cfg = Upstream()
    with respx.mock(assert_all_called=False) as m:
        m.post(f"{_UP}/api/auth/test-encrypt").mock(return_value=httpx.Response(
            200, json={"code": 200, "data": {"password": "enc", "timestamp": 1}}))
        m.post(f"{_UP}/api/auth/login").mock(return_value=httpx.Response(
            200, json={"code": 200, "data": {"token": "e2e-jwt", "expires_in": 43200}}))
        m.route(method="GET", url__regex=rf"{_UP}/api/goods/categories").mock(
            side_effect=lambda req: httpx.Response(200, json={"code": 200, "data": cfg.categories}))
        m.route(url__regex=rf"{_UP}/api/goods/list").mock(
            side_effect=lambda req: httpx.Response(200, json={"code": 200, "data": {"list": cfg.goods}}))
        m.post(f"{_UP}/api/user/init").mock(return_value=httpx.Response(
            200, json={"code": 200, "data": {"paper_id": "", "user_name": ""}}))
        # billing.session（queryClientUser）：care handler 反查上机用户身份。
        # _extract/_fetch_client_user 读顶层字段（resp.json() 顶层），故不嵌 data 层。
        m.route(method="GET", url__regex=rf"{_UP}/api/client-user/").mock(
            side_effect=lambda req: httpx.Response(200, json={
                "code": 200, "paper_id": cfg.care_paper_id,
                "online_status": cfg.care_online_status,
                "area_name": "电竞区", "client_name": "测试机"}))
        # request_upstream 返回 resp.json() 整包 → reply_enhancer 读 result["data"]["total_balance"]
        # 对应 resp.json() 顶层；故 total_balance 放顶层（不再嵌一层 data）。
        m.route(url__regex=rf"{_UP}/api/balance").mock(
            side_effect=lambda req: httpx.Response(200, json={
                "code": 200, "total_balance": cfg.balance, "online": True, "area_name": "电竞区"}))
        # 兜底：任何没显式配的上游调用返 200 success，避免 respx 抛
        m.route(url__regex=rf"{_UP}.*").mock(
            return_value=httpx.Response(200, json={"code": 200, "success": True, "data": {}}))
        yield cfg


# ── httpx 打真 app（ASGITransport blocking，自带 auth 头）──
@pytest.fixture
async def e2e_client():
    from apps.moii.main import app
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://e2e", timeout=30,
        headers={"Authorization": f"Bearer {E2E_TOKEN}"},
    ) as client:
        yield client


# ── 真 PG + 按 paper_id 清理（targeted，不碰别人数据）──
@pytest.fixture
async def db():
    from core.db_pool import get_pool
    return await get_pool()


async def _cleanup_paper(pool, paper_id: str) -> None:
    async with pool.acquire() as c:
        await c.execute("DELETE FROM memory_facts   WHERE paper_id=$1", paper_id)
        await c.execute("DELETE FROM memory_fact_log WHERE paper_id=$1", paper_id)
        await c.execute("DELETE FROM memory_profiles WHERE paper_id=$1", paper_id)


def _chat_payload(query: str, paper_id: str, **inputs) -> dict:
    base = {"paper_id": paper_id, "site_id": SITE_ID}
    base.update(inputs)
    return {"query": query, "response_mode": "blocking", "user": paper_id, "inputs": base}


# helper 以 fixture 暴露（pytest 惯例，避免从 conftest 直接 import）
@pytest.fixture
def cleanup_paper():
    return _cleanup_paper


@pytest.fixture
def chat_payload():
    return _chat_payload
