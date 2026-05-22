"""S1 同问异答 e2e — 画像驱动 policy 选择，写进 memory_facts(style/policy_history)。

happy：DB seed 画像「偏好时段=通宵」→ user_memory 出现"通宵" → select_policy 因 warm boost(+0.30)
        选 **warm**（margin 0.29≥0.05 走 fresh argmax，确定）。
edge ：empty-fact 用户 → user_memory 空 → 权重=base(professional 0.34 vs warm/concise 0.33)，
        margin 0.01<0.05 走平局分支：无 cache 时 _argmax 取唯一最大 → **professional**（确定 default；
        conftest 已清 mp:policy cache 保证无 cache）。

强断言:断言记录的 policy_id 具体值 + happy/edge 选出不同 policy，证明 "画像→policy" 因果
（不是"只要 skill 跑就写一行"的假绿）。facts 从**本地 DB 读**(memory.get 直查 PG)，故 seed DB 而非 respx。
"""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.asyncio

# 「偏好时段=通宵」→ _facts_to_summary 输出"偏好时段: 通宵" → selector 命中"通宵"→ warm +0.30
_SEED_OVERNIGHT = (
    "INSERT INTO memory_facts "
    "(paper_id, category, key, value, value_type, confidence, source, scope, origin_site_id) "
    "VALUES ($1,'style','preferred_time','通宵','string',0.9,'inferred','syncable','e2e')"
)


async def _recorded_policy_id(db, paper_id):
    """读 memory_facts(style/policy_history) 最后一条选择的 policy_id。"""
    async with db.acquire() as c:
        v = await c.fetchval(
            "SELECT value FROM memory_facts WHERE paper_id=$1 AND category='style' AND key='policy_history'",
            paper_id,
        )
    if not v:
        return None
    entries = json.loads(v) if isinstance(v, str) else v
    return entries[-1]["policy_id"] if entries else None


async def test_s1_happy_profile_drives_warm_policy(
    e2e_client, fake_llm, mock_upstream, db, chat_payload, cleanup_paper
):
    """有"通宵"画像 → 选 warm 并记入 policy_history。"""
    paper = "E2E_S1_HAPPY"
    await cleanup_paper(db, paper)
    async with db.acquire() as c:
        await c.execute(_SEED_OVERNIGHT, paper)
    try:
        fake_llm.set_final_answer("好嘞，给你看看~")
        with patch("core.config.S1_MULTI_POLICY_ENABLED", True):
            resp = await e2e_client.post("/v1/chat-messages", json=chat_payload("推荐个吃的", paper))
        assert resp.status_code == 200, resp.text
        chosen = await _recorded_policy_id(db, paper)
        assert chosen == "warm", f"通宵画像应驱动选 warm，实际记录 {chosen!r}"
    finally:
        await cleanup_paper(db, paper)


async def test_s1_edge_empty_profile_falls_back_to_professional(
    e2e_client, fake_llm, mock_upstream, db, chat_payload, cleanup_paper
):
    """empty-fact 用户 → 无 boost → fallback 到 default(professional)，与 happy 选出不同 policy。"""
    paper = "E2E_S1_EDGE"
    await cleanup_paper(db, paper)   # 确保空 profile（无任何 seed）
    try:
        fake_llm.set_final_answer("好嘞，给你看看~")
        with patch("core.config.S1_MULTI_POLICY_ENABLED", True):
            resp = await e2e_client.post("/v1/chat-messages", json=chat_payload("推荐个吃的", paper))
        assert resp.status_code == 200, resp.text
        chosen = await _recorded_policy_id(db, paper)
        assert chosen == "professional", f"空画像应 fallback professional，实际记录 {chosen!r}"
    finally:
        await cleanup_paper(db, paper)
