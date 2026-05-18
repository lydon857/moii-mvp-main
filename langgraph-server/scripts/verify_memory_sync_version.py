"""sync_version 单调递增 + memory_facts/fact_log 一致性验证脚本（只读）。

verifies 3 个 invariant：
  (I1) memory_facts.sync_version >= 0（不能为负）
  (I2) memory_facts.source_count == sync_version + 1
       （首次 INSERT 后 source_count=1 / sync_version=0；每次 UPDATE 同步 +1）
  (I3) count(fact_log rows for given paper_id+category+key) == sync_version + 1
       （每次 _upsert_fact 都插一行 log → log 总数等于 UPSERT 次数）

任何一条破裂表示：
  - 并发写覆盖丢失（PG 行锁应阻止，但如果绕过 UPSERT 路径直接 UPDATE 就可能）
  - log 漏插（事务内 UPSERT 成功但 fact_log INSERT 失败 — _upsert_fact 实现错误）
  - 手动改库 / 灾难恢复后状态不一致

已知例外：
  - style.policy_history 由 engine/multi_policy/policy_history.py 直接维护，不写
    memory_fact_log，不适用本脚本的 memory_writer 不变量。

跑法（本地，连任意 PG）：
    DB_HOST=localhost DB_PORT=5432 DB_USER=test DB_PASSWORD=test DB_NAME=moii_test \\
        python scripts/verify_memory_sync_version.py

跑法（连测试 PG 容器示例）：
    docker run -d --name memwriter-test-pg \\
        -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=moii_test \\
        -p 55432:5432 pgvector/pgvector:pg16
    DB_HOST=localhost DB_PORT=55432 DB_USER=test DB_PASSWORD=test DB_NAME=moii_test \\
        python scripts/verify_memory_sync_version.py

退出码：
  0 = 全部通过
  1 = 发现 ≥1 条 invariant violation
  2 = 连接 / 查询失败 / 缺 asyncpg
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Iterable

_DIRECT_WRITE_KEYS = {
    ("style", "policy_history"),
}


def check_consistency(
    facts: Iterable[dict],
    log_counts: dict[tuple, int],
) -> list[str]:
    """纯函数核心校验逻辑，便于单测。

    Args:
        facts: 每条含 paper_id, category, key, sync_version, source_count
        log_counts: {(paper_id, category, key): count}

    Returns:
        issues 列表，空表示全部通过。
    """
    issues: list[str] = []
    for f in facts:
        key3 = (f["paper_id"], f["category"], f["key"])
        if (f["category"], f["key"]) in _DIRECT_WRITE_KEYS:
            continue

        sv = f["sync_version"]
        sc = f["source_count"]
        log_n = log_counts.get(key3, 0)
        expected = sv + 1

        if sv < 0:
            issues.append(
                f"[I1] NEGATIVE_VERSION {key3} sync_version={sv}（应 >= 0）"
            )
        if sc != expected:
            issues.append(
                f"[I2] SOURCE_COUNT_MISMATCH {key3} source_count={sc} "
                f"expected={expected}（= sync_version + 1）"
            )
        if log_n != expected:
            issues.append(
                f"[I3] LOG_COUNT_MISMATCH {key3} fact_log_rows={log_n} "
                f"expected={expected}（= sync_version + 1）— 可能 log 漏插或并发覆盖"
            )
    return issues


async def _fetch_data(conn) -> tuple[list[dict], dict[tuple, int]]:
    """从 DB 拉 facts + log_counts。"""
    facts_rows = await conn.fetch("""
        SELECT paper_id, category, key, sync_version, source_count
        FROM memory_facts
        WHERE NOT (category = 'style' AND key = 'policy_history')
    """)
    log_rows = await conn.fetch("""
        SELECT paper_id, category, key, COUNT(*) AS n
        FROM memory_fact_log
        GROUP BY paper_id, category, key
    """)
    facts = [dict(r) for r in facts_rows]
    log_counts = {(r["paper_id"], r["category"], r["key"]): r["n"] for r in log_rows}
    return facts, log_counts


async def main() -> int:
    try:
        import asyncpg
    except ImportError:
        print("asyncpg 未安装，无法连接 DB", file=sys.stderr)
        return 2

    dsn = {
        "host": os.environ.get("DB_HOST", "localhost"),
        "port": int(os.environ.get("DB_PORT", "5432")),
        "user": os.environ.get("DB_USER", "postgres"),
        "password": os.environ.get("DB_PASSWORD", ""),
        "database": os.environ.get("DB_NAME", "moii"),
    }
    try:
        conn = await asyncpg.connect(**dsn)
    except Exception as exc:
        print(f"DB 连接失败：{exc}", file=sys.stderr)
        return 2

    try:
        facts, log_counts = await _fetch_data(conn)
    finally:
        await conn.close()

    issues = check_consistency(facts, log_counts)

    print(f"扫描完成：facts={len(facts)}，log_groups={len(log_counts)}")
    if not issues:
        print("✅ 所有 invariant 通过")
        return 0

    print(f"⚠️  发现 {len(issues)} 条 invariant 违反：", file=sys.stderr)
    for line in issues[:50]:
        print(f"  - {line}", file=sys.stderr)
    if len(issues) > 50:
        print(f"  ... 还有 {len(issues) - 50} 条已截断", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
