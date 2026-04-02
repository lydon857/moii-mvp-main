"""
对话历史持久化 + 画像学习
- 每轮对话存入 conversation_messages
- 会话结束时从历史中提取用户偏好，增量更新 user_profiles
"""

import asyncio
import json
import re
from datetime import datetime

import asyncpg

from config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD

DB_NAME = "pclaw"

pool: asyncpg.Pool | None = None
_pool_lock = asyncio.Lock()


async def get_pool() -> asyncpg.Pool:
    global pool
    if pool is None:
        async with _pool_lock:
            if pool is None:
                pool = await asyncpg.create_pool(
                    host=DB_HOST, port=DB_PORT,
                    user=DB_USER, password=DB_PASSWORD,
                    database=DB_NAME, min_size=2, max_size=10,
                )
    return pool


async def close_pool():
    global pool
    if pool:
        await pool.close()
        pool = None


# ── 消息存储 ──────────────────────────────────────────

async def save_message(
    session_id: int,
    paper_id: str,
    role: str,
    content: str,
    intent: str = "",
    tools_called: list[str] | None = None,
    metadata: dict | None = None,
) -> int:
    """保存一条对话消息"""
    p = await get_pool()
    async with p.acquire() as conn:
        msg_id = await conn.fetchval("""
            INSERT INTO conversation_messages
                (session_id, paper_id, role, content, intent, tools_called, metadata)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            RETURNING id
        """, session_id, paper_id, role, content, intent,
             tools_called or [], json.dumps(metadata or {}))

        # 更新 session 消息计数
        if session_id:
            await conn.execute(
                "UPDATE user_sessions SET message_count = message_count + 1 WHERE id = $1",
                session_id,
            )

    return msg_id


async def get_conversation_history(session_id: int, limit: int = 50) -> list[dict]:
    """获取一个会话的历史消息"""
    p = await get_pool()
    async with p.acquire() as conn:
        rows = await conn.fetch("""
            SELECT role, content, intent, tools_called, created_at
            FROM conversation_messages
            WHERE session_id = $1
            ORDER BY created_at ASC
            LIMIT $2
        """, session_id, limit)

    return [
        {
            "role": r["role"],
            "content": r["content"],
            "intent": r["intent"],
            "tools_called": r["tools_called"],
            "time": r["created_at"].strftime("%H:%M") if r["created_at"] else "",
        }
        for r in rows
    ]


async def get_recent_history_for_paper(paper_id: str, limit: int = 20) -> list[dict]:
    """获取用户最近的对话历史（跨会话）"""
    p = await get_pool()
    async with p.acquire() as conn:
        rows = await conn.fetch("""
            SELECT role, content, intent, created_at
            FROM conversation_messages
            WHERE paper_id = $1
            ORDER BY created_at DESC
            LIMIT $2
        """, paper_id, limit)

    return [
        {"role": r["role"], "content": r["content"], "intent": r["intent"]}
        for r in reversed(rows)
    ]


# ── 画像学习 ──────────────────────────────────────────

# 游戏关键词 → 游戏名映射
_GAME_PATTERNS = {
    r"\bLOL\b|英雄联盟": "英雄联盟",
    r"\bCS2?\b|反恐精英": "CS2",
    r"\bAPEX\b|Apex": "APEX",
    r"\bVALORANT\b|无畏契约|瓦罗兰特": "VALORANT",
    r"\bPUBG\b|绝地求生|吃鸡": "PUBG",
    r"永劫无间|永劫": "永劫无间",
    r"原神": "原神",
    r"黑神话|悟空": "黑神话悟空",
    r"DOTA": "DOTA2",
    r"怪物猎人|怪猎|MHW": "怪物猎人",
}

_FOOD_PATTERNS = {
    r"可乐": "可乐",
    r"红牛": "红牛",
    r"泡面": "泡面",
    r"薯片": "薯片",
    r"雪碧": "雪碧",
    r"奶茶": "奶茶",
    r"咖啡": "咖啡",
    r"炒饭": "炒饭",
    r"汉堡": "汉堡",
}


async def learn_from_session(session_id: int, paper_id: str) -> dict:
    """
    从一个完整会话中学习用户偏好，增量更新 user_profiles。
    返回学到了什么。
    """
    p = await get_pool()
    async with p.acquire() as conn:
        # 取该会话全部消息
        rows = await conn.fetch("""
            SELECT role, content, intent, tools_called, metadata
            FROM conversation_messages
            WHERE session_id = $1 ORDER BY created_at
        """, session_id)

        if not rows:
            return {"learned": {}, "summary": "无对话记录"}

        # 取当前画像
        profile = await conn.fetchrow(
            "SELECT * FROM user_profiles WHERE paper_id = $1", paper_id
        )

    all_text = " ".join(r["content"] for r in rows)
    human_text = " ".join(r["content"] for r in rows if r["role"] == "human")
    intents = [r["intent"] for r in rows if r["intent"]]
    tools = []
    for r in rows:
        if r["tools_called"]:
            tools.extend(r["tools_called"])

    learned = {}

    # ── 学习游戏偏好 ──
    games_mentioned = set()
    for pattern, game_name in _GAME_PATTERNS.items():
        if re.search(pattern, all_text, re.IGNORECASE):
            games_mentioned.add(game_name)

    if games_mentioned:
        current = list(profile["favorite_games"]) if profile and profile["favorite_games"] else []
        new_games = [g for g in games_mentioned if g not in current]
        if new_games:
            learned["favorite_games"] = new_games

    # ── 学习食物偏好 ──
    food_mentioned = set()
    for pattern, food_name in _FOOD_PATTERNS.items():
        if re.search(pattern, all_text, re.IGNORECASE):
            food_mentioned.add(food_name)

    if food_mentioned:
        current = list(profile["favorite_food"]) if profile and profile["favorite_food"] else []
        new_food = [f for f in food_mentioned if f not in current]
        if new_food:
            learned["favorite_food"] = new_food

    # ── 学习时段偏好 ──
    if "通宵" in human_text or "包夜" in human_text:
        learned["preferred_time"] = "overnight"

    # ── 学习人数 ──
    group_match = re.search(r"(\d)[个人].*朋友|和(\d)个|(\d)人.*开黑", human_text)
    if group_match:
        n = int(group_match.group(1) or group_match.group(2) or group_match.group(3))
        learned["avg_group_size"] = n + 1  # 加上用户自己

    # ── 写入画像 ──
    if learned:
        p = await get_pool()
        async with p.acquire() as conn:
            if "favorite_games" in learned:
                for game in learned["favorite_games"]:
                    await conn.execute("""
                        UPDATE user_profiles SET
                            favorite_games = array_append(array_remove(favorite_games, $2), $2),
                            updated_at = NOW(), sync_version = sync_version + 1
                        WHERE paper_id = $1
                    """, paper_id, game)

                    await conn.execute("""
                        INSERT INTO profile_learn_log (paper_id, session_id, field_name, new_value, confidence)
                        VALUES ($1, $2, 'favorite_games', $3, 0.7)
                    """, paper_id, session_id, game)

            if "favorite_food" in learned:
                for food in learned["favorite_food"]:
                    await conn.execute("""
                        UPDATE user_profiles SET
                            favorite_food = array_append(array_remove(favorite_food, $2), $2),
                            updated_at = NOW(), sync_version = sync_version + 1
                        WHERE paper_id = $1
                    """, paper_id, food)

                    await conn.execute("""
                        INSERT INTO profile_learn_log (paper_id, session_id, field_name, new_value, confidence)
                        VALUES ($1, $2, 'favorite_food', $3, 0.8)
                    """, paper_id, session_id, food)

            if "preferred_time" in learned:
                await conn.execute("""
                    UPDATE user_profiles SET preferred_time = $2, updated_at = NOW(), sync_version = sync_version + 1
                    WHERE paper_id = $1
                """, paper_id, learned["preferred_time"])

                await conn.execute("""
                    INSERT INTO profile_learn_log (paper_id, session_id, field_name, new_value, confidence)
                    VALUES ($1, $2, 'preferred_time', $3, 0.6)
                """, paper_id, session_id, learned["preferred_time"])

            if "avg_group_size" in learned:
                await conn.execute("""
                    UPDATE user_profiles SET avg_group_size = $2, updated_at = NOW(), sync_version = sync_version + 1
                    WHERE paper_id = $1
                """, paper_id, learned["avg_group_size"])

    # ── 生成会话摘要 ──
    intent_summary = "、".join(set(intents)) if intents else "闲聊"
    topic_parts = []
    if games_mentioned:
        topic_parts.append(f"聊了{'/'.join(games_mentioned)}")
    if food_mentioned:
        topic_parts.append(f"点了{'/'.join(food_mentioned)}")
    if "billing" in intents:
        topic_parts.append("查了余额")
    if "fault" in intents:
        topic_parts.append("报了障")

    summary = "；".join(topic_parts) if topic_parts else f"聊了{intent_summary}"

    # 更新会话摘要
    p2 = await get_pool()
    async with p2.acquire() as conn:
        await conn.execute("""
            UPDATE user_sessions SET
                summary = $2, key_topics = $3,
                learned_preferences = $4, ended_at = NOW()
            WHERE id = $1
        """, session_id, summary, list(set(intents)),
             json.dumps(learned, ensure_ascii=False))

    return {
        "learned": learned,
        "summary": summary,
        "intents": list(set(intents)),
        "games": list(games_mentioned),
        "food": list(food_mentioned),
    }
