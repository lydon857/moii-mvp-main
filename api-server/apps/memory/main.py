"""
MOII 用户画像服务 — 独立 moii 数据库
功能：用户初始化、画像读写、行为记录、会话管理
后续支持：门店本地 ↔ 云端总控 同步（sync_version）
"""

import asyncio
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime

import asyncpg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from core.app_factory import create_app
from core.db import ensure_database, create_pool, ensure_moii_schema
from core.health import add_health_endpoint

logger = logging.getLogger("auto-learn")

# ── 配置 ──────────────────────────────────────────────
MEMORY_DB_NAME = os.getenv("DB_NAME", "moii")
AUTO_LEARN_INTERVAL = int(os.getenv("AUTO_LEARN_INTERVAL", 300))
AUTO_LEARN_IDLE = int(os.getenv("AUTO_LEARN_IDLE", 300))

pool: asyncpg.Pool | None = None


# ── Lifespan ──────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool
    await ensure_database(MEMORY_DB_NAME)
    pool = await create_pool(db_name=MEMORY_DB_NAME)
    async with pool.acquire() as conn:
        # 旧站点 PGDATA 已存在 → 绕过 postgres-init/02-create-moii-tables.sql，
        # 这里兜底建表（CREATE TABLE IF NOT EXISTS 幂等）
        await ensure_moii_schema(conn)
        # 向 user_sessions 补 machine_id 列(幂等)
        has_col = await conn.fetchval("""
            SELECT 1 FROM information_schema.columns
            WHERE table_name='user_sessions' AND column_name='machine_id'
        """)
        if not has_col:
            await conn.execute("ALTER TABLE user_sessions ADD COLUMN machine_id TEXT DEFAULT ''")
            logger.info("user_sessions: 已补 machine_id 列")
    task = asyncio.create_task(_auto_learn_loop())
    yield
    task.cancel()
    await pool.close()


app = create_app(
    title="MOII 用户画像服务",
    description="独立 moii 数据库，跨店用户画像+行为记录+会话管理",
    version="v2.0.0",
    lifespan=lifespan,
    cors=True,
)
add_health_endpoint(app, service="user-profile", get_pool=lambda: pool, db_name=MEMORY_DB_NAME)


# ── 数据模型 ──────────────────────────────────────────

class UserInitRequest(BaseModel):
    paper_id: str = Field(description="8圈用户标识")
    user_name: str = ""
    site_id: str = Field("", alias="store_id")
    store_name: str = ""
    machine_id: str = ""
    account_level: int = 0
    area_name: str = ""
    sex: int = 0

    model_config = {"populate_by_name": True}


class ActionInput(BaseModel):
    site_id: str = Field("", alias="store_id")
    session_id: int | None = None
    action_type: str = Field(description="game_play/order/query/complaint/chat")
    content: dict = {}
    text_content: str = ""

    model_config = {"populate_by_name": True}


class SessionEndInput(BaseModel):
    summary: str = ""
    key_topics: list[str] = []
    learned_preferences: dict = {}


class ProfileUpdate(BaseModel):
    favorite_games: list[str] | None = None
    favorite_food: list[str] | None = None
    preferred_genres: list[str] | None = None
    preferred_zone: str | None = None
    avg_group_size: int | None = None
    preferred_time: str | None = None
    communication_style: str | None = None
    tags: list[str] | None = None
    skill_level: str | None = None


# ── 辅助 ──────────────────────────────────────────────

def _build_memory_summary(user: dict, profile: dict | None, last_session: dict | None) -> str:
    """从用户数据生成自然语言 user_memory"""
    parts = []

    visits = user.get("total_visits", 0)
    if visits <= 1:
        parts.append("新客户，第一次来")
    elif visits > 30:
        parts.append(f"老客户，来过{visits}次")
    else:
        parts.append(f"来过{visits}次")

    if profile:
        if profile.get("favorite_games"):
            parts.append(f"常玩：{', '.join(profile['favorite_games'][:3])}")
        if profile.get("favorite_food"):
            drinks = {"可乐", "红牛", "雪碧", "奶茶", "咖啡", "矿泉水", "果汁", "冰茶", "脉动", "柠檬茶"}
            foods = {"泡面", "薯片", "辣条", "炒饭", "汉堡", "热狗", "鸡翅", "面包", "鸡爪", "炒面", "鸡排饭", "火腿肠"}
            user_drinks = [f for f in profile["favorite_food"] if f in drinks]
            user_foods = [f for f in profile["favorite_food"] if f in foods]
            user_other = [f for f in profile["favorite_food"] if f not in drinks and f not in foods]
            if user_drinks:
                parts.append(f"常喝：{', '.join(user_drinks[:3])}")
            if user_foods:
                parts.append(f"常吃：{', '.join(user_foods[:3])}")
            if user_other:
                parts.append(f"还喜欢：{', '.join(user_other[:2])}")
        if profile.get("preferred_zone"):
            parts.append(f"偏好{profile['preferred_zone']}")
        if profile.get("avg_group_size") and profile["avg_group_size"] > 1:
            parts.append(f"通常{profile['avg_group_size']}人一起来")
        if profile.get("preferred_time") == "overnight":
            parts.append("经常通宵")
        if profile.get("tags"):
            parts.append(f"标签：{', '.join(profile['tags'][:3])}")

    if last_session and last_session.get("summary"):
        parts.append(f"上次聊了：{last_session['summary'][:60]}")

    return "；".join(parts) if parts else "新用户"


# ── API 端点 ──────────────────────────────────────────

@app.post("/api/user/init", operation_id="user_init")
async def init_user(req: UserInitRequest):
    """
    用户初始化。顾客打开 AI 助手时调用。
    - paper_id 存在 → 更新访问记录，加载画像
    - paper_id 不存在 → 创建用户+空画像
    - 创建新会话
    - 返回 user_memory（注入 Agent）
    """
    async with pool.acquire() as conn:
        user = await conn.fetchrow("SELECT * FROM users WHERE paper_id = $1", req.paper_id)

        active_session = await conn.fetchrow("""
            SELECT id FROM user_sessions
            WHERE paper_id = $1 AND ended_at IS NULL
              AND created_at > NOW() - INTERVAL '10 minutes'
            ORDER BY created_at DESC LIMIT 1
        """, req.paper_id)
        is_continuation = active_session is not None

        if not user:
            await conn.execute("""
                INSERT INTO users (paper_id, user_name, sex, account_level,
                                   last_store_id, last_store_name, total_visits)
                VALUES ($1, $2, $3, $4, $5, $6, 1)
            """, req.paper_id, req.user_name, req.sex, req.account_level,
                 req.site_id, req.store_name)

            await conn.execute(
                "INSERT INTO user_profiles (paper_id) VALUES ($1) ON CONFLICT DO NOTHING",
                req.paper_id,
            )
            is_new = True
            user = await conn.fetchrow("SELECT * FROM users WHERE paper_id = $1", req.paper_id)
        else:
            if is_continuation:
                await conn.execute("""
                    UPDATE users SET last_seen_at = NOW(), updated_at = NOW()
                    WHERE paper_id = $1
                """, req.paper_id)
            else:
                await conn.execute("""
                    UPDATE users SET
                        last_seen_at = NOW(), last_store_id = $2, last_store_name = $3,
                        total_visits = total_visits + 1, updated_at = NOW(),
                        user_name = CASE WHEN $4 != '' THEN $4 ELSE user_name END
                    WHERE paper_id = $1
                """, req.paper_id, req.site_id, req.store_name, req.user_name)
            is_new = False
            user = await conn.fetchrow("SELECT * FROM users WHERE paper_id = $1", req.paper_id)

        profile = await conn.fetchrow(
            "SELECT * FROM user_profiles WHERE paper_id = $1", req.paper_id
        )

        last_session = await conn.fetchrow("""
            SELECT summary, key_topics FROM user_sessions
            WHERE paper_id = $1 ORDER BY created_at DESC LIMIT 1
        """, req.paper_id)

        if active_session:
            session_id = active_session["id"]
        else:
            session_id = await conn.fetchval("""
                INSERT INTO user_sessions (paper_id, store_id, store_name, machine_id)
                VALUES ($1, $2, $3, $4) RETURNING id
            """, req.paper_id, req.site_id, req.store_name, req.machine_id)

    user_memory = _build_memory_summary(dict(user), dict(profile) if profile else None, dict(last_session) if last_session else None)

    return {
        "summary": user_memory,
        "paper_id": req.paper_id,
        "user_name": user["user_name"],
        "site_id": req.site_id,
        "session_id": session_id,
        "is_new_user": is_new,
        "total_visits": user["total_visits"],
    }


@app.get("/api/user/{paper_id}", operation_id="get_user")
async def get_user(paper_id: str):
    """获取用户完整信息+画像+最近会话。"""
    async with pool.acquire() as conn:
        user = await conn.fetchrow("SELECT * FROM users WHERE paper_id = $1", paper_id)
        if not user:
            return {"summary": "用户不存在", "paper_id": paper_id, "found": False}

        profile = await conn.fetchrow(
            "SELECT * FROM user_profiles WHERE paper_id = $1", paper_id
        )

        sessions = await conn.fetch("""
            SELECT id, store_name, summary, key_topics, created_at
            FROM user_sessions WHERE paper_id = $1
            ORDER BY created_at DESC LIMIT 5
        """, paper_id)

        recent_actions = await conn.fetch("""
            SELECT action_type, content, text_content, created_at
            FROM user_actions WHERE paper_id = $1
            ORDER BY created_at DESC LIMIT 10
        """, paper_id)

    user_memory = _build_memory_summary(dict(user), dict(profile) if profile else None, dict(sessions[0]) if sessions else None)

    return {
        "summary": user_memory,
        "paper_id": paper_id,
        "found": True,
        "user": {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in dict(user).items()},
        "profile": {k: v for k, v in dict(profile).items()} if profile else None,
        "recent_sessions": [
            {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in dict(s).items()}
            for s in sessions
        ],
        "recent_actions": [
            {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in dict(a).items()}
            for a in recent_actions
        ],
    }


@app.post("/api/user/{paper_id}/action", operation_id="save_action")
async def save_action(paper_id: str, action: ActionInput):
    """记录用户行为。Agent 完成操作后调用。"""
    async with pool.acquire() as conn:
        action_id = await conn.fetchval("""
            INSERT INTO user_actions (paper_id, store_id, session_id, action_type, content, text_content)
            VALUES ($1, $2, $3, $4, $5, $6) RETURNING id
        """, paper_id, action.site_id, action.session_id, action.action_type,
             json.dumps(action.content), action.text_content)

        if action.action_type == "game_play" and action.content.get("game"):
            game = action.content["game"]
            await conn.execute("""
                UPDATE user_profiles SET
                    favorite_games = array_append(array_remove(favorite_games, $2), $2),
                    updated_at = NOW(), sync_version = sync_version + 1
                WHERE paper_id = $1
            """, paper_id, game)

        if action.action_type == "order" and action.content.get("item"):
            item = action.content["item"]
            await conn.execute("""
                UPDATE user_profiles SET
                    favorite_food = array_append(array_remove(favorite_food, $2), $2),
                    updated_at = NOW(), sync_version = sync_version + 1
                WHERE paper_id = $1
            """, paper_id, item)

        if action.session_id:
            await conn.execute("""
                UPDATE user_sessions SET message_count = message_count + 1
                WHERE id = $1
            """, action.session_id)

    return {"summary": f"已记录{action.action_type}行为", "action_id": action_id}


@app.post("/api/session/{session_id}/end", operation_id="end_session")
async def end_session(session_id: int, data: SessionEndInput):
    """结束会话。对话结束时调用，保存摘要+更新画像。"""
    async with pool.acquire() as conn:
        await conn.execute("""
            UPDATE user_sessions SET
                ended_at = NOW(), summary = $2, key_topics = $3, learned_preferences = $4
            WHERE id = $1
        """, session_id, data.summary, data.key_topics, json.dumps(data.learned_preferences))

        if data.learned_preferences:
            session = await conn.fetchrow("SELECT paper_id FROM user_sessions WHERE id = $1", session_id)
            if session:
                paper_id = session["paper_id"]
                prefs = data.learned_preferences

                if prefs.get("preferred_zone"):
                    await conn.execute(
                        "UPDATE user_profiles SET preferred_zone = $2, sync_version = sync_version + 1 WHERE paper_id = $1",
                        paper_id, prefs["preferred_zone"],
                    )
                if prefs.get("group_size"):
                    await conn.execute(
                        "UPDATE user_profiles SET avg_group_size = $2, sync_version = sync_version + 1 WHERE paper_id = $1",
                        paper_id, prefs["group_size"],
                    )

    return {"summary": "会话已结束", "session_id": session_id}


@app.put("/api/user/{paper_id}/profile", operation_id="update_profile")
async def update_profile(paper_id: str, data: ProfileUpdate):
    """手动更新用户画像。"""
    updates = []
    params = [paper_id]
    idx = 2

    for field, value in data.model_dump(exclude_none=True).items():
        updates.append(f"{field} = ${idx}")
        params.append(value)
        idx += 1

    if not updates:
        raise HTTPException(400, "没有要更新的字段")

    updates.append("updated_at = NOW()")
    updates.append("sync_version = sync_version + 1")

    async with pool.acquire() as conn:
        await conn.execute(
            f"UPDATE user_profiles SET {', '.join(updates)} WHERE paper_id = $1",
            *params,
        )

    return {"summary": "画像已更新", "paper_id": paper_id}


@app.post("/api/learn/by-machine/{machine_id}", operation_id="learn_by_machine")
async def learn_by_machine(machine_id: str):
    """
    前端关闭聊天窗口时调用，只需传 machine_id。
    通过 user_actions 表关联找到该机器最近的活跃会话并触发画像学习。
    """
    if not re.fullmatch(r'(?:PC|VIP)\d{1,5}', machine_id, re.IGNORECASE):
        return {"summary": "机器号格式不对", "machine_id": machine_id}
    async with pool.acquire() as conn:
        session = await conn.fetchrow("""
            SELECT id, paper_id FROM user_sessions
            WHERE ended_at IS NULL AND message_count > 0
              AND machine_id = $1
            ORDER BY created_at DESC LIMIT 1
        """, machine_id.upper())
        if not session:
            return {"summary": "无活跃会话", "machine_id": machine_id}

        result = await _auto_learn_session(conn, session["id"], session["paper_id"])
        return result or {"summary": "无对话记录", "machine_id": machine_id}


@app.post("/api/session/{session_id}/learn", operation_id="learn_session")
async def learn_session(session_id: int):
    """
    前端主动触发画像学习。
    desktop-pet 关闭聊天窗口 / webapp-conversation 页面离开时调用。
    """
    async with pool.acquire() as conn:
        session = await conn.fetchrow(
            "SELECT paper_id, ended_at FROM user_sessions WHERE id = $1", session_id
        )
        if not session:
            return {"error": "会话不存在", "session_id": session_id}
        if session["ended_at"]:
            return {"summary": "会话已结束，无需重复学习", "session_id": session_id}

        result = await _auto_learn_session(conn, session_id, session["paper_id"])
        return result or {"summary": "无对话记录", "session_id": session_id}


# ── 自动画像学习 ─────────────────────────────────────────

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


async def _auto_learn_session(conn, session_id: int, paper_id: str):
    """对单个会话执行画像学习"""
    msgs = await conn.fetch("""
        SELECT role, content, intent FROM conversation_messages
        WHERE session_id = $1 ORDER BY created_at
    """, session_id)

    if not msgs:
        return None

    all_text = " ".join(m["content"] for m in msgs)
    human_text = " ".join(m["content"] for m in msgs if m["role"] == "human")
    intents = list(set(m["intent"] for m in msgs if m["intent"]))

    learned = {}

    profile = await conn.fetchrow("SELECT favorite_games, favorite_food FROM user_profiles WHERE paper_id = $1", paper_id)
    current_games = list(profile["favorite_games"]) if profile and profile["favorite_games"] else []
    current_food = list(profile["favorite_food"]) if profile and profile["favorite_food"] else []

    for pattern, game in _GAME_PATTERNS.items():
        if re.search(pattern, all_text, re.IGNORECASE) and game not in current_games:
            learned.setdefault("favorite_games", []).append(game)

    for pattern, food in _FOOD_PATTERNS.items():
        if re.search(pattern, human_text, re.IGNORECASE) and food not in current_food:
            learned.setdefault("favorite_food", []).append(food)

    if "通宵" in human_text or "包夜" in human_text:
        learned["preferred_time"] = "overnight"

    group_match = re.search(r"(\d)[个人].*朋友|和(\d)个|(\d)人.*开黑", human_text)
    if group_match:
        n = int(group_match.group(1) or group_match.group(2) or group_match.group(3))
        learned["avg_group_size"] = n + 1

    if learned:
        for game in learned.get("favorite_games", []):
            await conn.execute("""
                UPDATE user_profiles SET
                    favorite_games = array_append(array_remove(favorite_games, $2), $2),
                    updated_at = NOW(), sync_version = sync_version + 1
                WHERE paper_id = $1
            """, paper_id, game)

        for food in learned.get("favorite_food", []):
            await conn.execute("""
                UPDATE user_profiles SET
                    favorite_food = array_append(array_remove(favorite_food, $2), $2),
                    updated_at = NOW(), sync_version = sync_version + 1
                WHERE paper_id = $1
            """, paper_id, food)

        if "preferred_time" in learned:
            await conn.execute(
                "UPDATE user_profiles SET preferred_time = $2, updated_at = NOW(), sync_version = sync_version + 1 WHERE paper_id = $1",
                paper_id, learned["preferred_time"],
            )

        if "avg_group_size" in learned:
            await conn.execute(
                "UPDATE user_profiles SET avg_group_size = $2, updated_at = NOW(), sync_version = sync_version + 1 WHERE paper_id = $1",
                paper_id, learned["avg_group_size"],
            )

    topic_parts = []
    games_found = learned.get("favorite_games", [])
    food_found = learned.get("favorite_food", [])
    if games_found:
        topic_parts.append(f"聊了{'/'.join(games_found)}")
    if food_found:
        topic_parts.append(f"点了{'/'.join(food_found)}")
    if "billing" in intents:
        topic_parts.append("查了余额")
    if "fault" in intents:
        topic_parts.append("报了障")
    summary = "；".join(topic_parts) if topic_parts else "闲聊"

    await conn.execute("""
        UPDATE user_sessions SET
            summary = $2, key_topics = $3,
            learned_preferences = $4, ended_at = NOW()
        WHERE id = $1
    """, session_id, summary, intents, json.dumps(learned, ensure_ascii=False))

    return {"session_id": session_id, "paper_id": paper_id, "learned": learned, "summary": summary}


async def _auto_learn_loop():
    """后台定时扫描空闲会话，自动触发画像学习"""
    await asyncio.sleep(10)
    while True:
        try:
            async with pool.acquire() as conn:
                idle_sessions = await conn.fetch("""
                    SELECT s.id, s.paper_id
                    FROM user_sessions s
                    WHERE s.ended_at IS NULL
                      AND s.message_count > 0
                      AND s.created_at < NOW() - ($1 * INTERVAL '1 second')
                      AND NOT EXISTS (
                          SELECT 1 FROM conversation_messages cm
                          WHERE cm.session_id = s.id
                            AND cm.created_at > NOW() - ($1 * INTERVAL '1 second')
                      )
                    LIMIT 10
                """, AUTO_LEARN_IDLE)

                for s in idle_sessions:
                    try:
                        result = await _auto_learn_session(conn, s["id"], s["paper_id"])
                        if result and result["learned"]:
                            logger.info("自动学习: session=%s paper=%s learned=%s", s["id"], s["paper_id"], result["learned"])
                        else:
                            await conn.execute(
                                "UPDATE user_sessions SET ended_at = NOW() WHERE id = $1 AND ended_at IS NULL",
                                s["id"],
                            )
                    except Exception:
                        logger.warning("自动学习 session %s 失败", s["id"], exc_info=True)

        except Exception:
            logger.warning("自动学习循环异常", exc_info=True)

        await asyncio.sleep(AUTO_LEARN_INTERVAL)
