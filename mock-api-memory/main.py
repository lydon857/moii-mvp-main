"""
8PClaw 用户画像服务 — 独立 pclaw 数据库
功能：用户初始化、画像读写、行为记录、会话管理
后续支持：门店本地 ↔ 云端总控 同步（sync_version）
"""

import os
import json
from datetime import datetime, timedelta
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

# ── 配置 ──────────────────────────────────────────────
DB_HOST = os.getenv("DB_HOST", "db_postgres")
DB_PORT = int(os.getenv("DB_PORT", 5432))
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "difyai123456")
DB_NAME = os.getenv("DB_NAME", "pclaw")  # 独立数据库，不再用 dify

pool: asyncpg.Pool = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool
    pool = await asyncpg.create_pool(
        host=DB_HOST, port=DB_PORT,
        user=DB_USER, password=DB_PASSWORD,
        database=DB_NAME, min_size=2, max_size=10,
    )
    yield
    await pool.close()


app = FastAPI(
    title="8PClaw 用户画像服务",
    description="独立 pclaw 数据库，跨店用户画像+行为记录+会话管理",
    version="v2.0.0",
    lifespan=lifespan,
)


# ── 数据模型 ──────────────────────────────────────────

class UserInitRequest(BaseModel):
    paper_id: str = Field(description="8圈用户标识")
    user_name: str = ""
    store_id: str = ""
    store_name: str = ""
    account_level: int = 0
    area_name: str = ""
    sex: int = 0


class ActionInput(BaseModel):
    store_id: str = ""
    session_id: int | None = None
    action_type: str = Field(description="game_play/order/query/complaint/chat")
    content: dict = {}
    text_content: str = ""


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
            parts.append(f"爱吃喝：{', '.join(profile['favorite_food'][:3])}")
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
        # 查找用户
        user = await conn.fetchrow("SELECT * FROM users WHERE paper_id = $1", req.paper_id)

        if not user:
            # 新用户
            await conn.execute("""
                INSERT INTO users (paper_id, user_name, sex, account_level,
                                   last_store_id, last_store_name, total_visits)
                VALUES ($1, $2, $3, $4, $5, $6, 1)
            """, req.paper_id, req.user_name, req.sex, req.account_level,
                 req.store_id, req.store_name)

            await conn.execute(
                "INSERT INTO user_profiles (paper_id) VALUES ($1) ON CONFLICT DO NOTHING",
                req.paper_id,
            )
            is_new = True
            user = await conn.fetchrow("SELECT * FROM users WHERE paper_id = $1", req.paper_id)
        else:
            # 老用户 → 更新
            await conn.execute("""
                UPDATE users SET
                    last_seen_at = NOW(), last_store_id = $2, last_store_name = $3,
                    total_visits = total_visits + 1, updated_at = NOW(),
                    user_name = CASE WHEN $4 != '' THEN $4 ELSE user_name END
                WHERE paper_id = $1
            """, req.paper_id, req.store_id, req.store_name, req.user_name)
            is_new = False
            user = await conn.fetchrow("SELECT * FROM users WHERE paper_id = $1", req.paper_id)

        # 加载画像
        profile = await conn.fetchrow(
            "SELECT * FROM user_profiles WHERE paper_id = $1", req.paper_id
        )

        # 最近会话摘要
        last_session = await conn.fetchrow("""
            SELECT summary, key_topics FROM user_sessions
            WHERE paper_id = $1 ORDER BY created_at DESC LIMIT 1
        """, req.paper_id)

        # 创建新会话
        session_id = await conn.fetchval("""
            INSERT INTO user_sessions (paper_id, store_id, store_name)
            VALUES ($1, $2, $3) RETURNING id
        """, req.paper_id, req.store_id, req.store_name)

    user_memory = _build_memory_summary(dict(user), dict(profile) if profile else None, dict(last_session) if last_session else None)

    return {
        "summary": user_memory,
        "paper_id": req.paper_id,
        "user_name": user["user_name"],
        "store_id": req.store_id,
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
        """, paper_id, action.store_id, action.session_id, action.action_type,
             json.dumps(action.content), action.text_content)

        # 自动更新画像（简单聚合）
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

        # 更新会话消息计数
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

        # 根据 learned_preferences 增量更新画像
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


@app.get("/health", operation_id="health")
async def health():
    try:
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        return {"status": "ok", "service": "user-profile", "database": DB_NAME, "db": "connected"}
    except Exception as e:
        return {"status": "degraded", "service": "user-profile", "db": str(e)}
