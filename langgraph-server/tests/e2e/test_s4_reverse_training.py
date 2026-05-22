"""S4 反向训练 e2e — 真 HTTP → 真 PG memory_facts 闭环。

happy：'记住我喜欢辣菜' → memory_facts 写 explicit_user 行 + memory_fact_log create（走正则，不依赖 LLM）
edge ：'记住'（空 subject）→ 不触发 → 不写任何 fact
"""
from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.asyncio

_PAPER_HAPPY = "E2E_S4_HAPPY"
_PAPER_EDGE = "E2E_S4_EDGE"
_PAPER_LOOP = "E2E_S4_LOOP"


async def test_s4_happy_writes_explicit_user_fact(
    e2e_client, fake_llm, mock_upstream, db, chat_payload, cleanup_paper
):
    """记住我喜欢辣菜 → memory_facts 落 source=explicit_user + memory_fact_log create
    + 用户收到确认话术（不是 clarify 兜底）。"""
    await cleanup_paper(db, _PAPER_HAPPY)
    try:
        resp = await e2e_client.post(
            "/v1/chat-messages", json=chat_payload("记住我喜欢辣菜", _PAPER_HAPPY)
        )
        assert resp.status_code == 200, resp.text
        # 用户可见回复必须是确认话术（dispatcher short-circuit）。
        # 守护 explicit_memory_written channel 声明回归（漏声明 → LangGraph 丢弃 → 退化成 clarify 兜底）。
        ans = resp.json()["answer"]
        assert "已记下" in ans, f"应回确认话术，实际：{ans}"

        async with db.acquire() as c:
            facts = await c.fetch(
                "SELECT category,key,value,source FROM memory_facts WHERE paper_id=$1",
                _PAPER_HAPPY,
            )
            logs = await c.fetch(
                "SELECT action,key FROM memory_fact_log WHERE paper_id=$1", _PAPER_HAPPY
            )
        assert any(f["source"] == "explicit_user" for f in facts), f"facts={[dict(f) for f in facts]}"
        assert any(f["key"] == "taste_pref" and "辣" in (f["value"] or "") for f in facts)
        assert any(lg["action"] == "create" for lg in logs)
    finally:
        await cleanup_paper(db, _PAPER_HAPPY)


async def test_s4_edge_blank_subject_writes_nothing(
    e2e_client, fake_llm, mock_upstream, db, chat_payload, cleanup_paper
):
    """'记住'(后无主体)→ detect_trigger 无主体不触发(triggered=False);且消息过短
    (len<4)classify 路径被 _should_skip_llm 短路 → 两条路都不写 fact。"""
    await cleanup_paper(db, _PAPER_EDGE)
    try:
        resp = await e2e_client.post(
            "/v1/chat-messages", json=chat_payload("记住", _PAPER_EDGE)
        )
        assert resp.status_code == 200, resp.text

        async with db.acquire() as c:
            n = await c.fetchval(
                "SELECT count(*) FROM memory_facts WHERE paper_id=$1", _PAPER_EDGE
            )
        assert n == 0, f"edge 不该写 fact，却有 {n} 行"
    finally:
        await cleanup_paper(db, _PAPER_EDGE)


async def test_s4_edge_trigger_but_no_extractable_subject_writes_nothing(
    e2e_client, fake_llm, mock_upstream, db, chat_payload, cleanup_paper
):
    """'记住啊啊啊'→ detect_trigger 命中(triggered=True)但 parse 抽不到偏好(返 (True, []))
    → 走 intake 的"触发但抽空"分支(triggered and not facts → 不写)→ 不写 fact。
    与 blank-subject('记住')case 互补:那条是 detect_trigger 不触发，这条是触发但抽空。"""
    paper = "E2E_S4_EDGE2"
    await cleanup_paper(db, paper)
    try:
        resp = await e2e_client.post(
            "/v1/chat-messages", json=chat_payload("记住啊啊啊", paper)
        )
        assert resp.status_code == 200, resp.text
        async with db.acquire() as c:
            n = await c.fetchval(
                "SELECT count(*) FROM memory_facts WHERE paper_id=$1", paper
            )
        assert n == 0, f"触发但抽空不该写 fact，却有 {n} 行"
    finally:
        await cleanup_paper(db, paper)


async def test_s4_closed_loop_taste_pref_flows_into_food_recommendation(
    e2e_client, fake_llm, mock_upstream, db, chat_payload, cleanup_paper
):
    """闭环：'记住我喜欢辣' 写入 → 后续 food 查询时"口味偏好: 辣"流入 food 推荐 prompt。
    即偏好被后续推荐消费（intake.py:393 把 taste_pref 拼进 user_memory → food skill 上下文）。
    stub LLM 限制：验偏好"流入推荐上下文"这条 wiring；LLM 实际如何用它非 stub 可验。"""
    await cleanup_paper(db, _PAPER_LOOP)
    try:
        # turn 1：写入辣偏好（reverse_training）
        r1 = await e2e_client.post(
            "/v1/chat-messages", json=chat_payload("记住我喜欢辣菜", _PAPER_LOOP)
        )
        assert r1.status_code == 200, r1.text

        # turn 2：同一用户 food 查询 → 偏好应被 intake 从 DB 加载并注入 food skill prompt
        fake_llm.calls.clear()
        fake_llm.set_final_answer("给你看看~")
        r2 = await e2e_client.post(
            "/v1/chat-messages", json=chat_payload("推荐饮料", _PAPER_LOOP)
        )
        assert r2.status_code == 200, r2.text

        blob = json.dumps(fake_llm.calls, ensure_ascii=False, default=str)
        assert "口味偏好" in blob and "辣" in blob, "辣偏好未流入 food 推荐上下文（闭环断）"
    finally:
        await cleanup_paper(db, _PAPER_LOOP)
