"""memory_writer 入口 validation 边界测试（真 PG）。

覆盖 task 6 个边界中**未在 #128 / #132 完成的 3 个**：
  - #2 value=null / 缺 key → raise ValueError；不触发 SQL
  - #3 value > 10KB：string 截断 + 标记；array refuse + raise
  - #5 confidence [0,1] 边界：clamp + warn（dead code 防御性 —— v0a）

#1 同 key 累加 / #4 5 并发已在 tests/integration/test_memory_writer_concurrent.py 覆盖。
#6 覆盖率指标由跑 pytest --cov 验证（80%+）。

跑法（沿用 #128 PG 容器）：
    DB_HOST=localhost DB_PORT=55432 DB_USER=test DB_PASSWORD=test DB_NAME=moii_test \\
        .venv/bin/python -m pytest tests/integration/test_memory_writer_validation.py -v
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid

import pytest


_REQUIRED_ENV = {"DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME"}


pytestmark = [
    pytest.mark.skipif(
        not _REQUIRED_ENV.issubset(os.environ),
        reason=f"需设置 {_REQUIRED_ENV}（启 PG 容器后跑）",
    ),
    # PR #139 范围外：本文件按 docstring "#128 PG 容器" 设计（DB_NAME=moii_test，
    # docker-compose.test.yml 起的独立容器）。在 GH Actions service-container
    # 模型（DB_NAME=bot8p / 共享 postgres svc）下 _setup_schema 的
    # get_pool() → _ensure_database() 链会挂死（实证：CI run 26137271941 跑到
    # test_merged_array_exceeds_cap_raises_value_error 卡满 20s timeout）。
    # 适配工作量超出 PR #139（CI 基础设施）范围 —— 单独留 follow-up 任务。
    pytest.mark.skipif(
        os.environ.get("CI", "").lower() == "true",
        reason="memory_writer integration tests 需 docker-compose.test.yml；"
               "GH Actions service-container 适配留作 PR #139 后续任务",
    ),
]


# ── Fixtures（沿用 #128 conftest 的 _setup_schema / _reset_db_pool）─


@pytest.fixture(autouse=True)
async def _setup_schema():
    """每个 test reset pool + TRUNCATE 干净状态。"""
    import core.db_pool
    core.db_pool._pool = None
    pool = await core.db_pool.get_pool()
    async with pool.acquire() as conn:
        await conn.execute("TRUNCATE memory_facts, memory_fact_log RESTART IDENTITY CASCADE")
    yield
    async with pool.acquire() as conn:
        await conn.execute("TRUNCATE memory_facts, memory_fact_log RESTART IDENTITY CASCADE")


def _make_fact(value: str = "v1", key_suffix: str = "") -> dict:
    return {
        "category": "spending",
        "key": f"last_balance{key_suffix}",
        "value": value,
        "value_type": "string",
        "source": "inferred",
        "scope": "syncable",
    }


async def _conn_count(paper_id: str) -> tuple[int, int]:
    """返 (memory_facts 行数, memory_fact_log 行数)。"""
    from core.db_pool import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        n_facts = await conn.fetchval(
            "SELECT COUNT(*) FROM memory_facts WHERE paper_id=$1", paper_id,
        )
        n_log = await conn.fetchval(
            "SELECT COUNT(*) FROM memory_fact_log WHERE paper_id=$1", paper_id,
        )
    return n_facts, n_log


# ── #2 value=null / 缺 key ─────────────────────────────


@pytest.mark.asyncio
async def test_value_null_raises_at_python_layer_no_sql():
    """fact['value']=None → _upsert_fact 入口 raise ValueError；不调 SQL（memory_facts + fact_log 都 0）。"""
    from memory.memory_writer import _upsert_fact
    from core.db_pool import get_pool

    paper_id = "P_NULL"
    fact = _make_fact()
    fact["value"] = None

    pool = await get_pool()
    async with pool.acquire() as conn:
        with pytest.raises(ValueError, match="missing or null value"):
            await _upsert_fact(conn, paper_id, fact, "c1", "store_X")

    # 没写任何行
    n_facts, n_log = await _conn_count(paper_id)
    assert n_facts == 0 and n_log == 0, f"raise 后不应写 DB，实际 facts={n_facts} log={n_log}"


@pytest.mark.asyncio
async def test_value_missing_key_raises_at_python_layer():
    """fact 缺 'value' key（caller 构造遗漏）→ 同样 raise ValueError。"""
    from memory.memory_writer import _upsert_fact
    from core.db_pool import get_pool

    paper_id = "P_NOKEY"
    fact = {"category": "x", "key": "k"}   # 没 value key

    pool = await get_pool()
    async with pool.acquire() as conn:
        with pytest.raises(ValueError, match="missing or null value"):
            await _upsert_fact(conn, paper_id, fact, "c1", "store_X")

    n_facts, n_log = await _conn_count(paper_id)
    assert n_facts == 0 and n_log == 0


@pytest.mark.asyncio
async def test_value_non_string_type_raises_at_python_layer():
    """fact['value'] 是非 str 类型（int / list / dict）→ raise ValueError；不调 SQL。

    asyncpg 把非 str 绑到 TEXT 列会抛 InvalidParameterValueError，比早期在
    Python 层 catch 难定位；validation 应在入口拦截。
    """
    from memory.memory_writer import _upsert_fact
    from core.db_pool import get_pool

    paper_id = "P_TYPE"
    pool = await get_pool()

    bad_values = [
        42,                       # int
        [1, 2, 3],                # list (caller 忘了 json.dumps)
        {"a": 1},                 # dict
        3.14,                     # float
        b"bytes",                 # bytes
    ]
    async with pool.acquire() as conn:
        for v in bad_values:
            fact = _make_fact()
            fact["value"] = v
            with pytest.raises(ValueError, match="value must be str"):
                await _upsert_fact(conn, paper_id, fact, "c1", "store_X")

    n_facts, n_log = await _conn_count(paper_id)
    assert n_facts == 0 and n_log == 0, "5 个非 str value 全 raise，DB 应空"


@pytest.mark.asyncio
async def test_save_facts_skips_null_value_returns_partial_count():
    """save_facts 路径：5 个 fact 其中 1 个 value=None → save_facts 返 4（不抛，retry 框架兜底）。"""
    from memory.memory_writer import save_facts

    paper_id = "P_PARTIAL_NULL"
    facts = [_make_fact(key_suffix=f"_{i}", value=f"v{i}") for i in range(5)]
    facts[2]["value"] = None   # 第 3 个空

    n = await save_facts(paper_id, facts, conversation_id="c1", site_id="store_X")
    assert n == 4, f"5 个 fact 中 1 个 null，应返 4 成功，实际 {n}"

    n_facts, _ = await _conn_count(paper_id)
    assert n_facts == 4   # DB 真只 4 行


# ── #3 value > 10KB ────────────────────────────────────


@pytest.mark.asyncio
async def test_value_long_string_truncated_in_db_with_marker():
    """value=string 11000 字符 → DB 存 10000 字符 (9986 + '...[truncated]')。"""
    from memory.memory_writer import _upsert_fact
    from core.db_pool import get_pool

    paper_id = "P_LONG_STR"
    long_value = "x" * 11000
    fact = _make_fact(value=long_value)

    pool = await get_pool()
    async with pool.acquire() as conn:
        await _upsert_fact(conn, paper_id, fact, "c1", "store_X")

        row = await conn.fetchrow(
            "SELECT value FROM memory_facts WHERE paper_id=$1", paper_id,
        )
    stored = row["value"]
    assert len(stored) == 10000, f"应截断到 10000，实际 {len(stored)}"
    assert stored.endswith("...[truncated]"), f"应含 marker，实际尾部={stored[-30:]!r}"
    assert stored.startswith("x" * 100)   # 前部分保留


@pytest.mark.asyncio
async def test_value_long_array_refused_with_validation_error():
    """value=array 序列化后超 10KB → raise ValueError；不写 DB。"""
    from memory.memory_writer import _upsert_fact
    from core.db_pool import get_pool

    paper_id = "P_LONG_ARR"
    # 200 个长字符串拼 JSON list 远超 10KB
    big_arr = [f"item_{i}_" + "x" * 100 for i in range(200)]
    fact = {
        "category": "food", "key": "favorite_drinks",
        "value": json.dumps(big_arr, ensure_ascii=False),
        "value_type": "array",
        "source": "inferred", "scope": "syncable",
    }

    pool = await get_pool()
    async with pool.acquire() as conn:
        with pytest.raises(ValueError, match="array value too large"):
            await _upsert_fact(conn, paper_id, fact, "c1", "store_X")

    n_facts, n_log = await _conn_count(paper_id)
    assert n_facts == 0 and n_log == 0


@pytest.mark.asyncio
async def test_array_value_invalid_json_refused_at_entry_no_sql():
    """PR #137 2nd P2-B：value_type=array + 非合法 JSON → 入口 raise，不触发 SQL。

    防御场景：首次插入若不验 JSON，"not-json" 会被直接写入 array column，
    下游消费方 json.loads 失败回退到 raw string，静默错误。
    """
    from memory.memory_writer import _upsert_fact
    from core.db_pool import get_pool

    paper_id = "P_ARR_BAD_JSON"
    bad_facts = [
        ("not-json", "is not valid JSON"),
        ("{not even close}", "is not valid JSON"),
        ('"a string not list"', "must be a JSON list"),
        ('{"k": 1}', "must be a JSON list"),
        ("123", "must be a JSON list"),
    ]

    pool = await get_pool()
    async with pool.acquire() as conn:
        for bad_value, match in bad_facts:
            fact = {
                "category": "food", "key": "drinks_bad",
                "value": bad_value, "value_type": "array",
                "source": "inferred", "scope": "syncable",
            }
            with pytest.raises(ValueError, match=match):
                await _upsert_fact(conn, paper_id, fact, "c1", "store_X")

    n_facts, n_log = await _conn_count(paper_id)
    assert n_facts == 0 and n_log == 0, "全部 raise → DB 应空"


@pytest.mark.asyncio
async def test_concurrent_array_merge_does_not_lose_items():
    """PR #137 2nd P2-A：advisory_xact_lock 串行化同 (paper_id, key) 的 array merge。

    无锁时典型现象：N 个 writer 并发 SELECT old=[], 各算 [item_i], 互相覆盖 →
    最终只剩最后一个 writer 的 item。加锁后期望全部 N 个 item 都被合并入。

    加固策略（reviewer 角度更稳）：N=10 并发，跨 3 轮独立 (paper_id, key) 跑，
    每轮要求全部 N 个 item 入库；单轮幸运不现 race 的概率被压到极低。
    """
    import asyncio
    from memory.memory_writer import save_facts
    from core.db_pool import get_pool

    N = 10
    ROUNDS = 3
    site = "store_X"
    pool = await get_pool()

    for round_i in range(ROUNDS):
        paper_id = f"P_CONC_ARR_R{round_i}"
        key_name = f"fav_drinks_conc_r{round_i}"

        async def writer(i: int) -> int:
            fact = {
                "category": "food", "key": key_name,
                "value": json.dumps([f"item_{i}"], ensure_ascii=False),
                "value_type": "array",
                "source": "inferred", "scope": "syncable",
            }
            return await save_facts(
                paper_id, [fact], conversation_id=f"r{round_i}_c{i}", site_id=site,
            )

        results = await asyncio.gather(*(writer(i) for i in range(N)))
        assert all(r == 1 for r in results), (
            f"round {round_i}: 全部 writer 应成功，实际 {results}"
        )

        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT value, source_count FROM memory_facts "
                "WHERE paper_id=$1 AND key=$2", paper_id, key_name,
            )
        assert row is not None, f"round {round_i}: row 缺失"
        merged = json.loads(row["value"])
        assert set(merged) == {f"item_{i}" for i in range(N)}, (
            f"round {round_i}: advisory_lock 失效 — {N} 个并发 item 应全合并，"
            f"实际只有 {merged}（缺 {set(f'item_{i}' for i in range(N)) - set(merged)}）；"
            f"source_count={row['source_count']}（SQL atomic OK）"
        )
        assert row["source_count"] == N, (
            f"round {round_i}: source_count 应 = {N}（SQL 累加 atomic），"
            f"实际 {row['source_count']}"
        )


@pytest.mark.asyncio
async def test_merged_array_exceeds_cap_raises_value_error():
    """PR #137 P2 fix：array merge 后再次校验 size。

    漏洞场景：旧 array ~9KB（入参 check 通过）→ 写入；新 array ~5KB（入参 check 通过）→
    _upsert_fact array merge 路径合并后 ~14KB，绕过新加的 10KB validation。
    Fix：merge 完成后再次 len(value) > _MAX_VALUE_CHARS check，超就 raise。
    """
    from memory.memory_writer import _upsert_fact, _MAX_VALUE_CHARS
    from core.db_pool import get_pool

    paper_id = "P_ARR_MERGE_OVER"

    # 旧 array：15 个长 item ≈ 9.6KB，<10KB 单独过入参 check
    old_arr = [f"old_item_{i}_" + "x" * 620 for i in range(15)]
    old_value = json.dumps(old_arr, ensure_ascii=False)
    assert len(old_value) < _MAX_VALUE_CHARS, f"测试前提：旧值单独 < 10KB（实际 {len(old_value)}）"

    # 新 array：10 个长 item ≈ 6.4KB，<10KB 单独过入参 check；
    # merge dedup 后 = 15 + 10 = 25 → [:20]：15 old + 5 new = 20 × ~635 ≈ 12.7KB > 10KB
    new_arr = [f"new_item_{i}_" + "x" * 620 for i in range(10)]
    new_value = json.dumps(new_arr, ensure_ascii=False)
    assert len(new_value) < _MAX_VALUE_CHARS, f"测试前提：新值单独 < 10KB（实际 {len(new_value)}）"

    pool = await get_pool()
    async with pool.acquire() as conn:
        # 第 1 次：旧值写入（入参 check OK，旧 DB 空 → 不走 merge 分支）
        old_fact = {
            "category": "food", "key": "drink_list",
            "value": old_value, "value_type": "array",
            "source": "inferred", "scope": "syncable",
        }
        await _upsert_fact(conn, paper_id, old_fact, "c_old", "store_X")

        # 第 2 次：新值入参 OK，但 merge 后 ~14KB → raise（P2 fix 触发点）
        new_fact = {
            "category": "food", "key": "drink_list",
            "value": new_value, "value_type": "array",
            "source": "inferred", "scope": "syncable",
        }
        with pytest.raises(ValueError, match="merged array value too large"):
            await _upsert_fact(conn, paper_id, new_fact, "c_new", "store_X")

        # 第 2 次 raise 前不应写 DB，旧值仍在
        row = await conn.fetchrow(
            "SELECT value FROM memory_facts WHERE paper_id=$1 AND key='drink_list'",
            paper_id,
        )
    assert row is not None, "第 1 次旧值应已写入"
    assert row["value"] == old_value, "第 2 次 raise 后旧值不应被覆盖"


@pytest.mark.asyncio
async def test_value_short_string_no_truncation():
    """对照：value 在 10000 字符内 → 原样写入。"""
    from memory.memory_writer import _upsert_fact
    from core.db_pool import get_pool

    paper_id = "P_SHORT"
    fact = _make_fact(value="just a normal value")

    pool = await get_pool()
    async with pool.acquire() as conn:
        await _upsert_fact(conn, paper_id, fact, "c1", "store_X")
        row = await conn.fetchrow(
            "SELECT value FROM memory_facts WHERE paper_id=$1", paper_id,
        )
    assert row["value"] == "just a normal value"


# ── #5 confidence [0,1] 边界（v0a：clamp + warn，dead code 防御）─


@pytest.mark.parametrize("caller_confidence,should_warn", [
    (-0.5, True),     # 越界负
    (1.5, True),      # 越界正
    (0.7, False),     # 范围内
    (0.0, False),     # 边界
    (1.0, False),     # 边界
], ids=["negative", "above_one", "mid", "zero", "one"])
@pytest.mark.asyncio
async def test_confidence_validation_clamp_path(caller_confidence, should_warn, caplog):
    """v0a 验证：caller 传越界 confidence → log warn；DB 存的仍是 source 决定的值
    (inferred=0.5)，因为 _upsert_fact 不读 fact['confidence']（dead code 防御性 validation）。

    这个测试同时**保护未来误改 v0b**：如果有人改成 'desired_confidence = fact["confidence"]'
    让 caller 的越界值真生效，这个测试会立刻 fail。
    """
    import logging
    from memory.memory_writer import _upsert_fact
    from core.db_pool import get_pool

    paper_id = f"P_CONF_{caller_confidence}".replace(".", "_").replace("-", "neg")
    fact = _make_fact()
    fact["confidence"] = caller_confidence

    caplog.set_level(logging.WARNING, logger="memory.memory_writer")

    pool = await get_pool()
    async with pool.acquire() as conn:
        await _upsert_fact(conn, paper_id, fact, "c1", "store_X")
        row = await conn.fetchrow(
            "SELECT confidence FROM memory_facts WHERE paper_id=$1", paper_id,
        )

    # 关键：DB 存的是 source-decided default（inferred=0.5），不是 caller 传的
    # 这是 v0a dead code 行为；如果未来误改成 v0b，断言会 fail 提示
    assert row["confidence"] == pytest.approx(0.5, abs=0.01), (
        f"v0a dead code: DB confidence 应为 source default 0.5，实际 {row['confidence']}；"
        f"如果这条 fail，说明有人改成了 v0b 让 caller 的 {caller_confidence} 生效，破坏 source 语义"
    )

    # 越界的应该有 warn log
    out_of_range_warns = [
        r for r in caplog.records if "越界 [0,1]" in r.getMessage()
    ]
    if should_warn:
        assert len(out_of_range_warns) >= 1, (
            f"caller_confidence={caller_confidence} 越界应触发 warn，实际 log={[r.getMessage() for r in caplog.records]}"
        )
    else:
        assert len(out_of_range_warns) == 0, (
            f"caller_confidence={caller_confidence} 在范围内不该 warn 越界"
        )


@pytest.mark.asyncio
async def test_confidence_non_numeric_does_not_crash(caplog):
    """边界：caller 传非数字 confidence（如字符串）→ 日志 warn 但不抛。"""
    import logging
    from memory.memory_writer import _upsert_fact
    from core.db_pool import get_pool

    paper_id = "P_CONF_STR"
    fact = _make_fact()
    fact["confidence"] = "not-a-number"

    caplog.set_level(logging.WARNING, logger="memory.memory_writer")

    pool = await get_pool()
    async with pool.acquire() as conn:
        # 不应抛
        await _upsert_fact(conn, paper_id, fact, "c1", "store_X")
        row = await conn.fetchrow(
            "SELECT confidence FROM memory_facts WHERE paper_id=$1", paper_id,
        )

    assert row is not None   # 写入成功（dead code）
    assert any("非数字" in r.getMessage() for r in caplog.records)
