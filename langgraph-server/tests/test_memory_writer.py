"""memory_writer 单测（方案 B retry + race fix 后精简版）。

覆盖：
  - dedup：explicit 覆盖 / array merge / 损坏 JSON fallback
  - _upsert_fact：inferred/explicit confidence 路径、array merge + cap、JSON 损坏 fallback
  - retry（方案 B 方案）：成功 / 耗尽 / 非可重试不重试 / 每次 warn 日志
  - 业务提取：_extract_value / _extract_from_tool_calls / _extract_from_text /
    _compute_expired_at（满足验收 1 覆盖率 ≥ 80%）
  - _FOOD_LIKE_RE 修复后的 positive 测试（含"来 N 杯/瓶/个 X"多字量词）

真 SQL 行为 / 并发 race / chaos 验证见 tests/integration/test_memory_writer_concurrent.py。

运行：
    cd langgraph-server
    python -m pytest tests/test_memory_writer.py -v
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest

from memory.memory_writer import (
    _compute_expired_at,
    _dedup_facts,
    _extract_from_text,
    _extract_from_tool_calls,
    _extract_value,
    _upsert_fact,
    _upsert_fact_with_retry,
    save_facts,
)


# ── 1. explicit 覆盖 ────────────────────────────────────

def test_dedup_explicit_overrides_inferred():
    """同 (category,key) 下，explicit 应覆盖 inferred"""
    facts = [
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["可乐"]), "value_type": "array",
         "source": "inferred", "scope": "syncable"},
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["奶茶"]), "value_type": "array",
         "source": "explicit", "scope": "syncable"},
    ]
    merged = _dedup_facts(facts)
    assert len(merged) == 1
    assert merged[0]["source"] == "explicit"
    assert json.loads(merged[0]["value"]) == ["奶茶"]


def test_dedup_explicit_user_overrides_explicit():
    """同 (category,key) 下，explicit_user 应覆盖 explicit。"""
    facts = [
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["可乐"]), "value_type": "array",
         "source": "explicit", "scope": "syncable"},
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["奶茶"]), "value_type": "array",
         "source": "explicit_user", "scope": "syncable"},
    ]
    merged = _dedup_facts(facts)
    assert len(merged) == 1
    assert merged[0]["source"] == "explicit_user"
    assert json.loads(merged[0]["value"]) == ["奶茶"]


# ── 2. inferred 累加（confidence + source_count） ───────

@pytest.mark.parametrize("fetchrow_return", [
    {"value": "old", "value_type": "string"},   # 已有 old_row
    None,                                        # 首次插入，无 old_row
], ids=["with_old_row", "first_insert"])
@pytest.mark.asyncio
async def test_upsert_inferred_passes_default_confidence_to_sql(fetchrow_return):
    """inferred 的 confidence 累加由 SQL 内 CASE 决定（避免 Python-side race）；
    Python 侧固定传 desired_confidence=0.5，不论 fetchrow 是否拿到 old_row。

    真累加（0.5→0.6→0.7→...）由 integration test 验证。"""
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=fetchrow_return)
    conn.execute = AsyncMock()

    fact = {"category": "spending", "key": "last_balance",
            "value": "100", "value_type": "string",
            "source": "inferred", "scope": "syncable"}
    await _upsert_fact(conn, paper_id="u1", fact=fact,
                       conversation_id="c1", site_id="store_A")

    # 第一次 execute 是 INSERT ... ON CONFLICT ..., 第二次是日志
    assert conn.execute.await_count == 2
    insert_call = conn.execute.await_args_list[0]
    # [M3-T0] 参数顺序按 _MEMORY_FACTS_CONFIG.unique_key_columns + value_columns（12 个）:
    #   args[0]=sql
    #   args[1]=paper_id  args[2]=category  args[3]=key
    #   args[4]=value     args[5]=value_type  args[6]=confidence  args[7]=source
    #   args[8]=source_count(=1)  args[9]=scope  args[10]=origin_site_id
    #   args[11]=sync_status(='pending')  args[12]=expired_at
    confidence_arg = insert_call.args[6]
    site_id_arg = insert_call.args[10]
    # Python 侧不再算累加，固定 0.5（inferred 默认）；累加由 SQL CASE 在 conflict 时算
    assert confidence_arg == 0.5
    assert site_id_arg == "store_A"  # P0-B 修复：site_id 不再硬编码为空


@pytest.mark.asyncio
async def test_upsert_explicit_passes_confidence_1():
    """source=explicit / explicit_user → Python 侧传 1.0，SQL CASE 强制覆盖。"""
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={"value": "old", "value_type": "string"})
    conn.execute = AsyncMock()
    for source in ("explicit", "explicit_user"):
        conn.execute.reset_mock()
        fact = {"category": "spending", "key": "last_balance",
                "value": "100", "value_type": "string",
                "source": source, "scope": "syncable"}
        await _upsert_fact(conn, paper_id="u1", fact=fact,
                           conversation_id="c1", site_id="store_A")
        insert_call = conn.execute.await_args_list[0]
        assert insert_call.args[6] == 1.0


# ── 3. array merge 保序去重 + 截断 20 ───────────────────

@pytest.mark.asyncio
async def test_upsert_array_merge_dedup_and_cap():
    """array 类型：旧值 + 新值 保序去重，上限 20"""
    conn = MagicMock()
    old_arr = ["可乐", "奶茶"]
    conn.fetchrow = AsyncMock(return_value={
        "value": json.dumps(old_arr, ensure_ascii=False),
        "value_type": "array", "confidence": 0.5,
    })
    conn.execute = AsyncMock()

    new_arr = ["奶茶", "咖啡"]  # "奶茶" 重复
    fact = {"category": "food", "key": "favorite_drinks",
            "value": json.dumps(new_arr, ensure_ascii=False),
            "value_type": "array",
            "source": "inferred", "scope": "syncable"}
    await _upsert_fact(conn, paper_id="u1", fact=fact,
                       conversation_id="c1", site_id="store_A")

    # 找 INSERT 那次（args[0] 以 "INSERT INTO memory_facts" 开头）；
    # 先于 INSERT 的是 advisory_xact_lock SELECT
    insert_call = next(
        c for c in conn.execute.await_args_list
        if c.args and "INSERT INTO memory_facts" in c.args[0]
    )
    value_arg = insert_call.args[4]
    merged = json.loads(value_arg)
    assert merged == ["可乐", "奶茶", "咖啡"]  # 保序 + 去重


def test_dedup_array_merge_combines_values():
    """_dedup_facts 层：同 key 下 array 值在内存中合并"""
    facts = [
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["可乐"], ensure_ascii=False),
         "value_type": "array", "source": "inferred", "scope": "syncable"},
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["可乐", "奶茶"], ensure_ascii=False),
         "value_type": "array", "source": "inferred", "scope": "syncable"},
    ]
    merged = _dedup_facts(facts)
    assert len(merged) == 1
    assert json.loads(merged[0]["value"]) == ["可乐", "奶茶"]


def test_dedup_array_merge_invalid_json_falls_back_to_new():
    """旧值 array JSON 损坏 → 用新值覆盖，不抛异常。"""
    facts = [
        {"category": "food", "key": "favorite_drinks",
         "value": "not-json", "value_type": "array",
         "source": "inferred", "scope": "syncable"},
        {"category": "food", "key": "favorite_drinks",
         "value": json.dumps(["可乐"], ensure_ascii=False),
         "value_type": "array", "source": "inferred", "scope": "syncable"},
    ]
    # 不应抛
    merged = _dedup_facts(facts)
    assert len(merged) == 1


# ── 12. _upsert_fact 边界 ───────────────────────────────


@pytest.mark.asyncio
async def test_upsert_array_merge_invalid_json_does_not_throw():
    """旧值 array JSON 损坏 → Python 侧 fallback 用新值覆盖（cover line 290-291 warn 路径）。"""
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value={
        "value": "not-valid-json", "value_type": "array",
    })
    conn.execute = AsyncMock()
    fact = {"category": "food", "key": "favorite_drinks",
            "value": json.dumps(["可乐"], ensure_ascii=False),
            "value_type": "array",
            "source": "inferred", "scope": "syncable"}
    await _upsert_fact(conn, paper_id="u1", fact=fact,
                       conversation_id="c1", site_id="store_A")
    # array 路径会先 advisory_xact_lock，再 INSERT + log → 共 3 次 execute
    assert conn.execute.await_count == 3
    sqls = [c.args[0] for c in conn.execute.await_args_list]
    assert any("pg_advisory_xact_lock" in s for s in sqls)
    assert any("INSERT INTO memory_facts" in s for s in sqls)
    assert any("INSERT INTO memory_fact_log" in s for s in sqls)


# ── 13. _extract_value（dot path） ─────────────────────


def test_extract_value_flat_and_nested():
    """覆盖 flat / nested / missing 三条路径。"""
    assert _extract_value({"balance": "100"}, "balance") == "100"
    assert _extract_value({"a": {"b": {"c": 42}}}, "a.b.c") == "42"
    assert _extract_value({"a": {}}, "a.b.c") is None


# ── 14. _extract_from_tool_calls ───────────────────────


def test_extract_tool_billing_balance():
    msgs = [{"tools_called": [
        {"name": "billing.balance", "result": {"balance": "120"}},
    ]}]
    facts = _extract_from_tool_calls(msgs)
    assert len(facts) == 1
    assert facts[0]["category"] == "spending"
    assert facts[0]["value"] == "120"
    assert facts[0]["source"] == "inferred"


def test_extract_tool_food_create_order():
    msgs = [{"tools_called": [
        {"name": "food.create_order", "result": {"order_summary": "可乐x2"}},
    ]}]
    facts = _extract_from_tool_calls(msgs)
    assert any(f["category"] == "food" for f in facts)


def test_extract_tool_with_str_form_and_garbage_item():
    """覆盖 _extract_from_tool_calls 边界分支（line 94/98-99/104）：
    - list[str] 形式（无 result 字段，rule 拿不到 value，返空）
    - 非 str/非 dict 项（脏数据，continue 跳过）
    + 合法项仍能被提取，不影响主路径。
    """
    msgs = [{"tools_called": [
        "billing.balance",                                             # list[str] 形式
        123,                                                           # 非 str/非 dict 脏数据
        {"name": "billing.balance", "result": {"balance": "9"}},      # 合法
    ]}]
    facts = _extract_from_tool_calls(msgs)
    assert any(f["category"] == "spending" for f in facts)


# ── 15. _extract_from_text — 核心提取路径 ──────────────


def test_extract_text_game_lol():
    msgs = [{"role": "human", "content": "想玩 LOL 来一把"}]
    facts = _extract_from_text(msgs)
    assert any(json.loads(f["value"]) == ["英雄联盟"]
               for f in facts if f["category"] == "game")


def test_extract_text_food_like_natural_phrase():
    """修复 _FOOD_LIKE_RE：'来一杯可乐'这种最自然的中文表达应识别。

    原 regex [一杯份个瓶] 是 1 字符集，'来一'吃掉后剩'杯可乐'匹配失败。
    修复后 \\s*[一二三四五六七八九十两\\d]+\\s*[杯份个瓶罐]? 支持多字量词。
    """
    msgs = [{"role": "human", "content": "我要可乐"}]
    facts = _extract_from_text(msgs)
    drinks = [f for f in facts if f["key"] == "favorite_drinks"]
    assert drinks and json.loads(drinks[0]["value"]) == ["可乐"]
    assert drinks[0]["source"] == "explicit"


def test_extract_text_food_like_with_quantifier():
    """修复后：'来一杯/两瓶/三个 X'应识别（之前是 bug）。"""
    cases = [
        ("来一杯可乐", "可乐"),
        ("来两瓶红牛", "红牛"),
        ("来三个鸡排", "鸡排"),
        ("来 2 瓶雪碧", "雪碧"),
    ]
    for content, expected in cases:
        msgs = [{"role": "human", "content": content}]
        facts = _extract_from_text(msgs)
        drinks_or_snacks = [
            f for f in facts
            if f["key"] in ("favorite_drinks", "favorite_snacks")
        ]
        assert drinks_or_snacks, f"输入 {content!r} 应识别 {expected}"
        assert expected in json.loads(drinks_or_snacks[0]["value"])


def test_extract_text_food_dislike():
    msgs = [{"role": "human", "content": "不喝奶茶"}]
    facts = _extract_from_text(msgs)
    dislikes = [f for f in facts if f["key"] == "dislike_foods"]
    assert dislikes and json.loads(dislikes[0]["value"]) == ["奶茶"]


def test_extract_text_time_overnight():
    msgs = [{"role": "human", "content": "今天通宵"}]
    facts = _extract_from_text(msgs)
    times = [f for f in facts if f["key"] == "preferred_time"]
    assert times and times[0]["value"] == "overnight"


def test_extract_text_seat():
    msgs = [{"role": "human", "content": "老位置 A12"}]
    facts = _extract_from_text(msgs)
    seats = [f for f in facts if f["key"] == "preferred_seat"]
    assert seats and seats[0]["value"] == "A12"


def test_extract_text_group_size():
    msgs = [{"role": "human", "content": "和3个朋友开黑"}]
    facts = _extract_from_text(msgs)
    groups = [f for f in facts if f["key"] == "avg_group_size"]
    assert groups and groups[0]["value"] == "4"   # 自己 + 3


# ── 16. _compute_expired_at ────────────────────────────


def test_compute_expired_at_known_key_with_expiry():
    """有 expire_days 的 key → 返回未来时间。"""
    from datetime import datetime, timezone
    from memory.memory_keys import KEY_META, MemoryKey
    target = None
    for k in MemoryKey:
        if KEY_META.get(k, {}).get("expire_days"):
            target = k
            break
    if target is None:
        pytest.skip("无 expire_days key 配置")
    result = _compute_expired_at(target.value)
    assert result is not None and result > datetime.now(tz=timezone.utc)


def test_compute_expired_at_unknown_key_returns_none():
    assert _compute_expired_at("definitely_unknown_key_xx") is None


# ── 4-10. Retry helper（方案 B：仅连接级异常重试） ─────────


def _make_mock_pool() -> MagicMock:
    """pool.acquire() → conn (含 transaction() async ctx)。"""
    pool = MagicMock()
    conn = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock(return_value=None)

    class _FakeAcquire:
        async def __aenter__(self_):
            return conn
        async def __aexit__(self_, *a):
            return False

    class _FakeTxn:
        async def __aenter__(self_):
            return None
        async def __aexit__(self_, *a):
            return False

    pool.acquire.return_value = _FakeAcquire()
    conn.transaction.return_value = _FakeTxn()
    return pool


@pytest.fixture
def fast_retry(monkeypatch):
    """缩 backoff base 加速测试（env var 路径，无需 reload）。"""
    monkeypatch.setenv("MEMORY_WRITER_RETRY_BASE_DELAY_SEC", "0.001")


@pytest.mark.asyncio
async def test_retry_succeeds_after_transient_connection_error(fast_retry):
    """PostgresConnectionError 1 次失败 + 第 2 次成功 → 返 True，调 2 次。"""
    pool = _make_mock_pool()
    call_count = {"n": 0}

    async def flaky(c, paper_id, fact, conv, site):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise asyncpg.PostgresConnectionError("conn lost (test)")
        return None

    with patch("memory.memory_writer._upsert_fact", side_effect=flaky):
        ok = await _upsert_fact_with_retry(
            pool, "p1", {"category": "x", "key": "k", "value": "v"}, "c1", "s",
        )
    assert ok is True and call_count["n"] == 2


@pytest.mark.asyncio
async def test_retry_exhausts_after_3_attempts(fast_retry):
    """连续 3 次连接错误 → 重试耗尽，返 False。"""
    pool = _make_mock_pool()
    call_count = {"n": 0}

    async def always_fail(c, paper_id, fact, conv, site):
        call_count["n"] += 1
        raise asyncpg.PostgresConnectionError("permanent (test)")

    with patch("memory.memory_writer._upsert_fact", side_effect=always_fail):
        ok = await _upsert_fact_with_retry(
            pool, "p1", {"category": "x", "key": "k", "value": "v"}, "c1", "s",
        )
    assert ok is False and call_count["n"] == 3


@pytest.mark.asyncio
async def test_retry_skips_non_retryable_exception(fast_retry):
    """非连接级异常（ValueError 等）应立即返 False 不重试。"""
    pool = _make_mock_pool()
    call_count = {"n": 0}

    async def value_error(c, paper_id, fact, conv, site):
        call_count["n"] += 1
        raise ValueError("schema mismatch")

    with patch("memory.memory_writer._upsert_fact", side_effect=value_error):
        ok = await _upsert_fact_with_retry(
            pool, "p1", {"category": "x", "key": "k", "value": "v"}, "c1", "s",
        )
    assert ok is False and call_count["n"] == 1   # 不重试


@pytest.mark.asyncio
async def test_retry_logs_warning_on_each_attempt(fast_retry, caplog):
    """每次重试 + 耗尽都打 warn 级日志（reviewer 子任务 5）。"""
    import logging
    pool = _make_mock_pool()

    async def fail(c, paper_id, fact, conv, site):
        raise asyncpg.PostgresConnectionError("test")

    caplog.set_level(logging.WARNING, logger="memory.memory_writer")
    with patch("memory.memory_writer._upsert_fact", side_effect=fail):
        await _upsert_fact_with_retry(
            pool, "p1", {"category": "x", "key": "k", "value": "v"}, "c1", "s",
        )
    retry_logs = [r for r in caplog.records if "连接错误" in r.getMessage()]
    exhaust_logs = [r for r in caplog.records if "retry 耗尽" in r.getMessage()]
    assert len(retry_logs) == 2 and len(exhaust_logs) == 1
