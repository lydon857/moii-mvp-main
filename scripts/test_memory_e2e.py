#!/usr/bin/env python3
"""
记忆系统 E2E 验收脚本 — 按 docs/testing/memory_e2e_plan.md 跑
用法:
    /tmp/mw-venv/bin/pip install -q httpx python-dotenv
    /tmp/mw-venv/bin/python scripts/test_memory_e2e.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import asyncpg
import httpx

# ── 环境 ────────────────────────────────────────
ENV = {}
# 本地 docker-compose 实际使用的是 .env，不是 .env.production
for line in Path("/Users/mouxiaojun/work/project/8claw/.env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, _, v = line.partition("=")
        ENV[k.strip()] = v.strip().strip('"').strip("'")

DB_DSN = f"postgresql://postgres:{ENV['DB_PASSWORD']}@localhost:5433/moii"
LG_BASE = "http://localhost:8100"
AUTH = {"Authorization": f"Bearer {ENV['LANGGRAPH_API_TOKEN']}"}

PAPER_ID = "e2e_memory_20260414"
SITE_ID = "5009992233"  # 使用有菜单数据的真实 site_id
CONV_1 = f"e2e_conv_1_{os.getpid()}"
CONV_2 = f"e2e_conv_2_{os.getpid()}"

RESULTS: list[tuple[str, bool, str]] = []


def step(name: str, ok: bool, detail: str = ""):
    RESULTS.append((name, ok, detail))
    mark = "[OK]" if ok else "[FAIL]"
    print(f"{mark} {name}" + (f"  — {detail}" if detail else ""))


# ── 0. 清理 + 准备 ──────────────────────────────
async def reset(pool: asyncpg.Pool):
    async with pool.acquire() as conn:
        await conn.execute("DELETE FROM memory_fact_log WHERE paper_id = $1", PAPER_ID)
        await conn.execute("DELETE FROM memory_facts WHERE paper_id = $1", PAPER_ID)
        await conn.execute("DELETE FROM memory_profiles WHERE paper_id = $1", PAPER_ID)
        await conn.execute(
            "DELETE FROM conversation_messages WHERE paper_id = $1", PAPER_ID
        )
        await conn.execute("DELETE FROM user_sessions WHERE paper_id = $1", PAPER_ID)
        # users + user_profiles 保留或创建
        await conn.execute("""
            INSERT INTO users (paper_id, user_name, account_level)
            VALUES ($1, 'E2E测试', 1)
            ON CONFLICT (paper_id) DO NOTHING
        """, PAPER_ID)
        await conn.execute("""
            INSERT INTO user_profiles (paper_id)
            VALUES ($1)
            ON CONFLICT DO NOTHING
        """, PAPER_ID)


# ── 1. 环境核查 ─────────────────────────────────
async def check_env(pool: asyncpg.Pool, client: httpx.AsyncClient):
    r = await client.get(f"{LG_BASE}/health", headers=AUTH)
    step("langgraph :8100 health", r.status_code == 200, r.text.strip())

    async with pool.acquire() as conn:
        cols = await conn.fetch("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name = 'memory_facts'
        """)
        col_names = [c["column_name"] for c in cols]
    has_paper = "paper_id" in col_names
    no_user = "user_id" not in col_names
    step(
        "memory_facts 列名 = paper_id（不是 user_id）",
        has_paper and no_user,
        f"cols={col_names}",
    )


# ── 2. Session 1 偏好采集 ────────────────────────
async def send_msg(client: httpx.AsyncClient, query: str, conv_id: str) -> dict:
    resp = await client.post(
        f"{LG_BASE}/v1/chat-messages",
        json={
            "query": query,
            "conversation_id": conv_id,
            "response_mode": "blocking",
            "inputs": {"paper_id": PAPER_ID, "site_id": SITE_ID},
            "user": PAPER_ID,
        },
        headers=AUTH,
        timeout=60,
    )
    return resp.json()


async def session_1(client: httpx.AsyncClient):
    msgs = ["老板来瓶可乐", "再来一瓶可乐吧，我就爱喝这个", "嗯老样子，可乐"]
    for i, m in enumerate(msgs, 1):
        r = await send_msg(client, m, CONV_1)
        ans = r.get("answer", "")[:60]
        step(f"Session1 msg#{i} 『{m}』", bool(r.get("answer")), f"ans={ans!r}")


# ── 3. Flush ────────────────────────────────────
async def flush(client: httpx.AsyncClient) -> dict:
    r = await client.post(
        f"{LG_BASE}/v1/session/{CONV_1}/flush",
        json={"paper_id": PAPER_ID, "site_id": SITE_ID},
        headers=AUTH,
        timeout=30,
    )
    body = r.json()
    step(
        "Flush /v1/session/{conv}/flush",
        r.status_code == 200 and body.get("facts_count", 0) >= 1,
        f"facts_count={body.get('facts_count')} site_id={body.get('site_id')!r}",
    )
    return body


# ── 4. 断言 A/B ─────────────────────────────────
async def assert_facts(pool: asyncpg.Pool) -> list[dict]:
    async with pool.acquire() as conn:
        rows = await conn.fetch("""
            SELECT category, key, value, source, confidence, source_count, origin_site_id
            FROM memory_facts WHERE paper_id = $1
            ORDER BY category, key
        """, PAPER_ID)
    facts = [dict(r) for r in rows]
    print(f"  memory_facts 行数={len(facts)}")
    for f in facts:
        print(f"    - {f}")

    has_cola = any(
        f["category"] == "food" and "可乐" in f["value"] for f in facts
    )
    step("断言A.1 facts 含 food.* 且 value 含 '可乐'", has_cola)

    drinks_row = next(
        (f for f in facts if f["key"] == "favorite_drinks"), None
    )
    step(
        f"断言A.2 favorite_drinks origin_site_id = {SITE_ID!r} (P0-B)",
        bool(drinks_row and drinks_row["origin_site_id"] == SITE_ID),
        f"实际={drinks_row['origin_site_id'] if drinks_row else None!r}",
    )

    async with pool.acquire() as conn:
        logs = await conn.fetch("""
            SELECT action, category, key, trigger FROM memory_fact_log
            WHERE paper_id = $1 ORDER BY created_at
        """, PAPER_ID)
    step(
        "断言B fact_log 至少 1 条 create",
        any(l["action"] == "create" for l in logs),
        f"log 数={len(logs)}",
    )
    return facts


# ── 5. 画像生成 ─────────────────────────────────
async def generate_profile():
    """在容器里直接调 profile_generator._generate_one"""
    proc = await asyncio.create_subprocess_exec(
        "docker", "exec", "moii-langgraph-server",
        "python", "-c",
        f"import asyncio; from profile_generator import _generate_one; "
        f"asyncio.run(_generate_one('{PAPER_ID}'))",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    step(
        "画像生成 _generate_one",
        proc.returncode == 0,
        f"rc={proc.returncode} stderr={err.decode()[:200]}",
    )


async def assert_profile(pool: asyncpg.Pool) -> str | None:
    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            SELECT local_profile, global_profile, fact_count
            FROM memory_profiles WHERE paper_id = $1
        """, PAPER_ID)
    if not row:
        step("断言C memory_profiles 行存在", False, "无记录")
        return None
    profile = row["local_profile"] or row["global_profile"] or ""
    print(f"  profile（{len(profile)} 字）: {profile[:200]}")
    step(
        "断言C local_profile 含 '可乐'",
        "可乐" in profile,
        f"profile={profile[:80]!r}",
    )
    return profile


# ── 6. Session 2 画像注入验证 ───────────────────
async def session_2(client: httpx.AsyncClient):
    # 推荐场景 — router 走 food 意图，food agent 从 user_memory 推荐常点饮料
    r = await send_msg(client, "给我推荐个饮料", CONV_2)
    ans = r.get("answer", "")
    print(f"  Session2 回复: {ans[:200]}")
    step(
        "Session2 Agent 回复引用 '可乐'（画像注入验证）",
        "可乐" in ans,
        f"answer={ans[:100]!r}",
    )


# ── 主流程 ──────────────────────────────────────
async def main():
    pool = await asyncpg.create_pool(DB_DSN, min_size=1, max_size=3)
    async with httpx.AsyncClient() as client:
        await reset(pool)
        await check_env(pool, client)
        await session_1(client)
        await flush(client)
        await assert_facts(pool)
        await generate_profile()
        await assert_profile(pool)
        await session_2(client)
    await pool.close()

    total = len(RESULTS)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print("\n" + "=" * 60)
    print(f"E2E 结果: {passed}/{total} pass")
    for name, ok, detail in RESULTS:
        mark = "✅" if ok else "❌"
        print(f"  {mark} {name}")
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    asyncio.run(main())
