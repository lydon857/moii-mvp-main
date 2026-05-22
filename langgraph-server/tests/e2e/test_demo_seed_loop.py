"""子任务 2：demo seed 用户跑完整链路 chat-messages → memory_writer 闭环。

seed 带画像的 demo 用户（demographics + game，照 scripts/demo-seed.sql 格式）→ 经真 HTTP 发
"记住我喜欢辣菜" → 断言新偏好经 memory_writer.save_facts 写入并**并入已有画像**（不覆盖）。

注：本 case 覆盖的是**显式记忆**这条 writer 路径（reverse_training intake → save_facts，与 S4 同源）。
auto-extract 那条（_persist_after_response → extract_and_save_facts）是 LLM 驱动且需 session_id，
stub LLM 下不可测，不在本 case 覆盖范围。

用测试自有的 CARD_E2E_DEMO（不动正式 CARD_DEMO_A_M），测后整 paper_id 清掉。
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio

_PAPER = "CARD_E2E_DEMO"

# 照 demo-seed.sql 的列与取值给 demo 用户铺底画像
_SEED_SQL = (
    "INSERT INTO memory_facts "
    "(paper_id, category, key, value, value_type, confidence, source, scope, origin_site_id) "
    "VALUES "
    "($1,'demographics','sex','male','string',1.0,'explicit','local','e2e'),"
    "($1,'game','main_game','CS2','string',0.9,'inferred','syncable','e2e')"
)


async def test_demo_seed_user_memory_writer_closed_loop(
    e2e_client, fake_llm, mock_upstream, db, chat_payload, cleanup_paper
):
    await cleanup_paper(db, _PAPER)
    async with db.acquire() as c:
        await c.execute(_SEED_SQL, _PAPER)
    try:
        resp = await e2e_client.post(
            "/v1/chat-messages", json=chat_payload("记住我喜欢辣菜", _PAPER)
        )
        assert resp.status_code == 200, resp.text
        assert "已记下" in resp.json()["answer"], f"应回确认话术，实际：{resp.json()['answer']}"

        async with db.acquire() as c:
            rows = await c.fetch(
                "SELECT category, key, source FROM memory_facts WHERE paper_id=$1", _PAPER
            )
        keys = {(r["category"], r["key"]) for r in rows}
        # 已有 demo 画像保留（闭环不覆盖）
        assert ("demographics", "sex") in keys, "demo seed 画像被丢了"
        assert ("game", "main_game") in keys, "demo seed 画像被丢了"
        # 闭环把新偏好写入（explicit_user）
        assert ("food", "taste_pref") in keys, "memory_writer 闭环没写入新偏好"
        assert any(
            r["category"] == "food" and r["key"] == "taste_pref" and r["source"] == "explicit_user"
            for r in rows
        ), "新偏好应为 explicit_user 来源"
    finally:
        await cleanup_paper(db, _PAPER)


_AE_PAPER = "E2E_AUTOEXTRACT"
_AE_TABLES = ("memory_facts", "conversation_messages", "user_sessions", "user_profiles", "users")


async def test_auto_extract_infers_facts_from_conversation(db):
    """memory_writer 的**自动提炼**路径(trigger=auto)：从对话消息正则提炼隐式偏好写库
    （非显式"记住"）。memory_writer 全程无 LLM(纯正则 _GAME_PATTERNS/_FOOD_LIKE_RE)，
    故 stub 下可确定性验证 —— 覆盖 demo 闭环里"auto 提炼"这条腿(原以为 stub 测不了)。"""
    from memory.memory_writer import extract_and_save_facts

    async def _clean():
        async with db.acquire() as c:
            for t in _AE_TABLES:
                await c.execute(f"DELETE FROM {t} WHERE paper_id=$1", _AE_PAPER)

    await _clean()
    try:
        # 身份认证前置(user_profiles FK→users) + 一条带可提炼偏好的会话消息
        async with db.acquire() as c:
            await c.execute("INSERT INTO users (paper_id, user_name) VALUES ($1,'测试')", _AE_PAPER)
            await c.execute("INSERT INTO user_profiles (paper_id) VALUES ($1)", _AE_PAPER)
            sid = await c.fetchval(
                "INSERT INTO user_sessions (paper_id, conversation_id, store_id) "
                "VALUES ($1,'conv_ae','e2e') RETURNING id", _AE_PAPER)
            await c.execute(
                "INSERT INTO conversation_messages (session_id, paper_id, role, content) "
                "VALUES ($1,$2,'human',$3)", sid, _AE_PAPER, "我超爱玩CS2，平时喜欢喝红牛")

        res = await extract_and_save_facts(
            "conv_ae", _AE_PAPER, trigger="auto", session_id=sid, site_id="e2e")
        assert res["facts_count"] >= 1, f"auto-extract 未写出 fact：{res}"

        async with db.acquire() as c:
            rows = await c.fetch(
                "SELECT category, key, source FROM memory_facts WHERE paper_id=$1", _AE_PAPER)
        keys = {(r["category"], r["key"]) for r in rows}
        assert ("game", "played_games") in keys, f"未从对话提炼出游戏偏好：{keys}"
        # 自动提炼来源应是 inferred（区别于显式"记住"的 explicit_user）
        game = next(r for r in rows if r["category"] == "game" and r["key"] == "played_games")
        assert game["source"] == "inferred", f"auto-extract 游戏偏好 source 应为 inferred，实际 {game['source']}"
    finally:
        await _clean()
