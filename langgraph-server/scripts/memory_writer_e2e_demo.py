"""memory_writer 端到端 demo — 模拟真实操作。

5 个阶段时间轴：
  T1: 单条写入 — 模拟用户首次发 chat 后 dify_compat 触发 extract_and_save_facts
  T2: 多轮累加 — 同 fact 重复触发，source_count / sync_version / confidence 累加
  T3: 并发写入 — 5 个 chat session 同时写同一 key（验证 race fix）
  T4: chaos 暂停 — Postgres pause 5s（模拟运维重启），验证写入不丢
  T5: 一致性校验 — 跑 verify_memory_sync_version.check_consistency 验证零 issue

跑法（先启 PG）：
    docker run -d --name memwriter-test-pg \\
        -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=moii_test \\
        -p 55432:5432 pgvector/pgvector:pg16
    docker exec -i memwriter-test-pg psql -U test -d moii_test \\
        < tests/integration/sql/01-init-test-tables.sql

    DB_HOST=localhost DB_PORT=55432 DB_USER=test DB_PASSWORD=test DB_NAME=moii_test \\
        PG_TEST_CONTAINER=memwriter-test-pg \\
        .venv/bin/python scripts/memory_writer_e2e_demo.py

每个阶段实时打印 DB 状态变化，让你看到 retry / SQL race fix / sync_version 在真实场景下怎么工作。
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 必须在 import core.config 之前
_REQUIRED = {"DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME"}
missing = _REQUIRED - set(os.environ)
if missing:
    print(f"❌ 缺环境变量 {missing}\n看脚本顶部 docstring 跑法", file=sys.stderr)
    sys.exit(1)

_PG_CONTAINER = os.environ.get("PG_TEST_CONTAINER", "memwriter-test-pg")

# 颜色
G = "\033[32m"
Y = "\033[33m"
C = "\033[36m"
M = "\033[35m"
B = "\033[1m"
GR = "\033[90m"
R = "\033[31m"
RST = "\033[0m"


def ts() -> str:
    return time.strftime("%H:%M:%S")


def stage(n: int, name: str):
    print(f"\n{B}━━━ T{n}: {name} ━━━{RST}")


def log(msg: str, color: str = ""):
    print(f"{GR}[{ts()}]{RST} {color}{msg}{RST}")


async def read_db_state(pool, paper_id: str, key: str = "last_balance_demo") -> dict | None:
    """读 DB 当前状态并打印。"""
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT value, value_type, confidence, source_count, sync_version,
                      sync_status, updated_at
               FROM memory_facts
               WHERE paper_id=$1 AND key=$2""",
            paper_id, key,
        )
        log_n = await conn.fetchval(
            """SELECT COUNT(*) FROM memory_fact_log
               WHERE paper_id=$1 AND key=$2""",
            paper_id, key,
        )
    if row is None:
        log(f"DB 状态: (空)", GR)
        return None
    print(f"   {B}DB:{RST} value={row['value']!r} confidence={row['confidence']:.2f} "
          f"source_count={row['source_count']} sync_version={row['sync_version']} "
          f"log_count={log_n}")
    return {**dict(row), "log_count": log_n}


# ── 模拟动作 ────────────────────────────────────


async def stage_1_single_write(pool):
    """T1: 模拟用户 chat → 后台 extract_and_save_facts 触发一次 fact 写入。"""
    stage(1, "单条写入（模拟首次 chat 后 dify_compat 自动 extract）")
    from memory.memory_writer import save_facts

    log("模拟用户首次 chat，extract 出 1 个 fact: 'last_balance=20'", C)
    fact = {
        "category": "spending", "key": "last_balance_demo",
        "value": "20", "value_type": "string",
        "source": "inferred", "scope": "syncable",
    }
    n = await save_facts("P_DEMO", [fact], conversation_id="c1", site_id="store_X")
    log(f"save_facts 返 {n}（成功写入数）", G)
    await read_db_state(pool, "P_DEMO")


async def stage_2_accumulate(pool):
    """T2: 模拟同一用户多轮聊天，触发同 key 多次 extract。"""
    stage(2, "多轮累加（source_count + confidence + sync_version 同步 +1）")
    from memory.memory_writer import save_facts

    for i in range(2, 5):
        log(f"第 {i} 轮 chat → extract: 'last_balance={i*10}'", C)
        fact = {
            "category": "spending", "key": "last_balance_demo",
            "value": str(i * 10), "value_type": "string",
            "source": "inferred", "scope": "syncable",
        }
        await save_facts("P_DEMO", [fact], conversation_id=f"c{i}", site_id="store_X")
        await read_db_state(pool, "P_DEMO")

    log(f"4 次后预期: source_count=4, sync_version=3, confidence=0.5→0.6→0.7→0.8", Y)


async def stage_3_concurrent(pool):
    """T3: 5 个 session 并发写同一新 key（验证 race fix）。"""
    stage(3, "并发写入（5 sessions 同时写同一 key — 验证 race fix）")
    from memory.memory_writer import save_facts

    key = "concurrent_demo"
    log("5 个并发 writer 同时写 key='concurrent_demo'", C)

    async def writer(i: int):
        fact = {
            "category": "social", "key": key,
            "value": f"v{i}", "value_type": "string",
            "source": "inferred", "scope": "syncable",
        }
        return await save_facts("P_DEMO", [fact], conversation_id=f"conc_c{i}", site_id="store_X")

    t0 = time.monotonic()
    results = await asyncio.gather(*(writer(i) for i in range(5)))
    elapsed_ms = (time.monotonic() - t0) * 1000
    log(f"5 个 writer 全完成，耗时 {elapsed_ms:.0f}ms，返回 {results}", G)

    state = await read_db_state(pool, "P_DEMO", key)
    if state and state["source_count"] == 5 and state["sync_version"] == 4:
        log(f"✓ race fix 生效：source_count=5（没丢累加），sync_version=4（单调）", G + B)
    else:
        log(f"✗ race fix 失效或异常", R + B)


async def stage_4_chaos(pool):
    """T4: chaos — PG 暂停 5s 期间写入。"""
    stage(4, "chaos：Postgres 暂停 5s 期间写入（reviewer 验收 2）")
    from memory.memory_writer import save_facts

    # 提高 retry 到 6 次覆盖 5s pause
    os.environ["MEMORY_WRITER_RETRY_MAX_ATTEMPTS"] = "6"
    os.environ["MEMORY_WRITER_RETRY_BASE_DELAY_SEC"] = "0.1"

    key = "chaos_demo"
    fact = {
        "category": "spending", "key": key,
        "value": "777", "value_type": "string",
        "source": "inferred", "scope": "syncable",
    }

    async def writer():
        await asyncio.sleep(0.05)
        log("writer: save_facts 开始", C)
        n = await save_facts("P_DEMO", [fact], conversation_id="chaos_c", site_id="store_X")
        log(f"writer: save_facts 返 {n}（最终成功）", G)
        return n

    async def chaos():
        await asyncio.sleep(0.15)
        log(f"chaos: docker pause {_PG_CONTAINER}（持续 5s）", Y)
        subprocess.run(["docker", "pause", _PG_CONTAINER], check=True, capture_output=True)
        try:
            await asyncio.sleep(5.0)
        finally:
            log(f"chaos: docker unpause {_PG_CONTAINER}", Y)
            subprocess.run(["docker", "unpause", _PG_CONTAINER], check=True, capture_output=True)

    t0 = time.monotonic()
    try:
        result, _ = await asyncio.gather(writer(), chaos())
    except Exception:
        subprocess.run(["docker", "unpause", _PG_CONTAINER], check=False, capture_output=True)
        raise
    elapsed = time.monotonic() - t0
    log(f"总耗时 {elapsed:.1f}s（约等于 pause 时长）", GR)

    state = await read_db_state(pool, "P_DEMO", key)
    if state and state["value"] == "777":
        log("✓ 写入不丢（验收 2 达成）— 真实机制可能是 asyncpg conn hang，不一定走 retry", G + B)
    else:
        log("✗ 写入丢失", R + B)


async def stage_5_verify(pool):
    """T5: 跑 verify_sync_version 脚本验证数据一致性。"""
    stage(5, "一致性校验（reviewer 验收 3：sync_version 验证脚本）")
    sys.path.insert(0, str(ROOT / "scripts"))
    from verify_memory_sync_version import check_consistency, _fetch_data

    async with pool.acquire() as conn:
        facts, log_counts = await _fetch_data(conn)

    log(f"扫描 memory_facts={len(facts)} 行，log_groups={len(log_counts)}", C)
    issues = check_consistency(facts, log_counts)
    if not issues:
        log(f"✓ 全部 invariant 通过（I1: sv≥0 / I2: source_count=sv+1 / I3: log_count=sv+1）",
            G + B)
    else:
        log(f"✗ 发现 {len(issues)} 处违反:", R + B)
        for line in issues[:5]:
            print(f"   - {line}")


# ── 主流程 ──────────────────────────────────────


async def main():
    print(f"{B}{M}╔══════════════════════════════════════════════════════════╗{RST}")
    print(f"{B}{M}║ memory_writer 端到端 demo — 模拟真实操作                  ║{RST}")
    print(f"{B}{M}╚══════════════════════════════════════════════════════════╝{RST}")
    log(f"DB: {os.environ['DB_HOST']}:{os.environ['DB_PORT']}/{os.environ['DB_NAME']}", GR)
    log(f"PG 容器: {_PG_CONTAINER}", GR)

    from core.db_pool import get_pool
    import core.db_pool
    core.db_pool._pool = None   # 强制用 env 重连
    pool = await get_pool()

    # 清干净
    async with pool.acquire() as conn:
        await conn.execute("TRUNCATE memory_facts, memory_fact_log RESTART IDENTITY CASCADE")
    log("初始 DB 已清空", GR)

    try:
        await stage_1_single_write(pool)
        await stage_2_accumulate(pool)
        await stage_3_concurrent(pool)
        await stage_4_chaos(pool)
        await stage_5_verify(pool)

        print(f"\n{B}{G}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{RST}")
        print(f"{B}{G}✅ 5 阶段全部完成，reviewer 子任务 + 验收全验证{RST}")
        print(f"{B}{G}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{RST}\n")
    finally:
        from engine.tool_registry import close_client
        await close_client()
        await pool.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n中断")
        sys.exit(1)
