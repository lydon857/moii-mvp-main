"""
8PClaw 用户记忆服务 — 跨店用户画像 + 行为记录 + 语义检索
使用 PostgreSQL + pgvector 存储
"""

import os
import json
import hashlib
from datetime import datetime, timedelta
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel


# ── 配置 ──────────────────────────────────────────────
DB_HOST = os.getenv("DB_HOST", "db_postgres")
DB_PORT = int(os.getenv("DB_PORT", 5432))
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "difyai123456")
DB_NAME = os.getenv("DB_NAME", "dify")  # 复用 Dify 的 PostgreSQL 实例
VECTOR_DIM = int(os.getenv("VECTOR_DIM", 768))  # qwen2.5 embedding 维度

pool: asyncpg.Pool = None

INIT_SQL = """
-- 启用 pgvector 扩展
CREATE EXTENSION IF NOT EXISTS vector;

-- 用户画像（聚合后的摘要）
CREATE TABLE IF NOT EXISTS pclaw_user_profiles (
    user_id       VARCHAR(128) PRIMARY KEY,
    nickname      VARCHAR(64),
    favorite_games TEXT[] DEFAULT '{}',
    favorite_food  TEXT[] DEFAULT '{}',
    preferred_zone VARCHAR(32) DEFAULT '',
    avg_group_size INT DEFAULT 1,
    visit_count    INT DEFAULT 0,
    total_hours    FLOAT DEFAULT 0,
    communication_style VARCHAR(16) DEFAULT 'normal',
    tags           TEXT[] DEFAULT '{}',
    last_store_id  VARCHAR(64) DEFAULT '',
    last_visit_at  TIMESTAMP,
    created_at     TIMESTAMP DEFAULT NOW(),
    updated_at     TIMESTAMP DEFAULT NOW()
);

-- 用户行为记录（原始事件）
CREATE TABLE IF NOT EXISTS pclaw_user_actions (
    id          SERIAL PRIMARY KEY,
    user_id     VARCHAR(128) NOT NULL,
    store_id    VARCHAR(64) DEFAULT '',
    session_id  VARCHAR(64) DEFAULT '',
    action_type VARCHAR(32) NOT NULL,
    content     JSONB DEFAULT '{}',
    text_content TEXT DEFAULT '',
    embedding   vector({dim}),
    created_at  TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_actions_user ON pclaw_user_actions(user_id);
CREATE INDEX IF NOT EXISTS idx_actions_time ON pclaw_user_actions(created_at DESC);

-- 对话摘要（每次会话结束后生成）
CREATE TABLE IF NOT EXISTS pclaw_conversation_summaries (
    id          SERIAL PRIMARY KEY,
    user_id     VARCHAR(128) NOT NULL,
    store_id    VARCHAR(64) DEFAULT '',
    summary     TEXT NOT NULL,
    key_topics  TEXT[] DEFAULT '{}',
    embedding   vector({dim}),
    created_at  TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_summaries_user ON pclaw_conversation_summaries(user_id);
""".replace("{dim}", str(VECTOR_DIM))


# ── 生命周期 ──────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool
    pool = await asyncpg.create_pool(
        host=DB_HOST, port=DB_PORT,
        user=DB_USER, password=DB_PASSWORD,
        database=DB_NAME, min_size=2, max_size=10,
    )
    # 初始化表结构
    async with pool.acquire() as conn:
        await conn.execute(INIT_SQL)
    yield
    await pool.close()


app = FastAPI(title="8PClaw 用户记忆服务", lifespan=lifespan)


# ── 数据模型 ──────────────────────────────────────────
class ActionInput(BaseModel):
    store_id: str = ""
    session_id: str = ""
    action_type: str  # game_play, order, query, complaint, chat
    content: dict = {}
    text_content: str = ""


class ConversationSummaryInput(BaseModel):
    store_id: str = ""
    summary: str
    key_topics: list[str] = []


class ProfileUpdate(BaseModel):
    nickname: str | None = None
    favorite_games: list[str] | None = None
    favorite_food: list[str] | None = None
    preferred_zone: str | None = None
    avg_group_size: int | None = None
    communication_style: str | None = None
    tags: list[str] | None = None


# ── API 端点 ──────────────────────────────────────────

@app.get("/api/memory/{user_id}")
async def get_user_memory(user_id: str, days: int = 30, limit: int = 10):
    """
    拉取用户完整记忆：画像 + 最近行为 + 对话摘要。
    这是 Dify Chatflow 在对话开始时调用的核心接口。
    """
    async with pool.acquire() as conn:
        # 1. 用户画像
        profile = await conn.fetchrow(
            "SELECT * FROM pclaw_user_profiles WHERE user_id = $1", user_id
        )

        # 2. 最近行为
        actions = await conn.fetch(
            """SELECT action_type, content, text_content, store_id, created_at
               FROM pclaw_user_actions
               WHERE user_id = $1 AND created_at > $2
               ORDER BY created_at DESC LIMIT $3""",
            user_id,
            datetime.now() - timedelta(days=days),
            limit,
        )

        # 3. 最近对话摘要
        summaries = await conn.fetch(
            """SELECT summary, key_topics, store_id, created_at
               FROM pclaw_conversation_summaries
               WHERE user_id = $1
               ORDER BY created_at DESC LIMIT 5""",
            user_id,
        )

    # 生成自然语言摘要给 Agent 用
    memory_parts = []

    if profile:
        p = dict(profile)
        if p.get("nickname"):
            memory_parts.append(f"昵称：{p['nickname']}")
        if p.get("favorite_games"):
            memory_parts.append(f"常玩：{', '.join(p['favorite_games'][:5])}")
        if p.get("favorite_food"):
            memory_parts.append(f"爱吃喝：{', '.join(p['favorite_food'][:3])}")
        if p.get("preferred_zone"):
            memory_parts.append(f"偏好区域：{p['preferred_zone']}")
        if p.get("avg_group_size") and p["avg_group_size"] > 1:
            memory_parts.append(f"通常{p['avg_group_size']}人一起来")
        if p.get("visit_count"):
            memory_parts.append(f"来过{p['visit_count']}次")
        if p.get("tags"):
            memory_parts.append(f"标签：{', '.join(p['tags'])}")

    if summaries:
        last = dict(summaries[0])
        memory_parts.append(f"上次聊了：{last['summary'][:100]}")

    recent_games = set()
    recent_orders = []
    for a in actions:
        a = dict(a)
        if a["action_type"] == "game_play" and a["content"].get("game"):
            recent_games.add(a["content"]["game"])
        if a["action_type"] == "order" and a["content"].get("item"):
            recent_orders.append(a["content"]["item"])

    if recent_games:
        memory_parts.append(f"最近玩了：{', '.join(list(recent_games)[:5])}")
    if recent_orders:
        memory_parts.append(f"最近点了：{', '.join(recent_orders[:3])}")

    summary_text = "；".join(memory_parts) if memory_parts else "新用户，暂无历史记忆"

    return {
        "summary": summary_text,
        "user_id": user_id,
        "profile": dict(profile) if profile else None,
        "recent_actions": [dict(a) for a in actions],
        "conversation_summaries": [dict(s) for s in summaries],
        "is_new_user": profile is None,
    }


@app.post("/api/memory/{user_id}/action")
async def save_action(user_id: str, action: ActionInput):
    """保存一条用户行为。每次工具调用、点单、游戏推荐后触发。"""
    async with pool.acquire() as conn:
        # 确保用户 profile 存在
        await conn.execute(
            """INSERT INTO pclaw_user_profiles (user_id, last_store_id, last_visit_at, visit_count)
               VALUES ($1, $2, NOW(), 1)
               ON CONFLICT (user_id) DO UPDATE SET
                   last_store_id = $2,
                   last_visit_at = NOW(),
                   updated_at = NOW()""",
            user_id, action.store_id,
        )

        # 保存行为
        action_id = await conn.fetchval(
            """INSERT INTO pclaw_user_actions
               (user_id, store_id, session_id, action_type, content, text_content)
               VALUES ($1, $2, $3, $4, $5, $6) RETURNING id""",
            user_id, action.store_id, action.session_id,
            action.action_type, json.dumps(action.content),
            action.text_content,
        )

        # 自动更新画像（简单聚合）
        if action.action_type == "game_play" and action.content.get("game"):
            game = action.content["game"]
            await conn.execute(
                """UPDATE pclaw_user_profiles
                   SET favorite_games = array_append(
                       array_remove(favorite_games, $2), $2
                   ), updated_at = NOW()
                   WHERE user_id = $1""",
                user_id, game,
            )

        if action.action_type == "order" and action.content.get("item"):
            item = action.content["item"]
            await conn.execute(
                """UPDATE pclaw_user_profiles
                   SET favorite_food = array_append(
                       array_remove(favorite_food, $2), $2
                   ), updated_at = NOW()
                   WHERE user_id = $1""",
                user_id, item,
            )

    return {
        "summary": f"已记录{action.action_type}行为",
        "action_id": action_id,
        "user_id": user_id,
    }


@app.post("/api/memory/{user_id}/summary")
async def save_conversation_summary(user_id: str, data: ConversationSummaryInput):
    """保存对话摘要。每次会话结束时调用。"""
    async with pool.acquire() as conn:
        summary_id = await conn.fetchval(
            """INSERT INTO pclaw_conversation_summaries
               (user_id, store_id, summary, key_topics)
               VALUES ($1, $2, $3, $4) RETURNING id""",
            user_id, data.store_id, data.summary, data.key_topics,
        )

    return {
        "summary": f"对话摘要已保存",
        "summary_id": summary_id,
        "user_id": user_id,
    }


@app.put("/api/memory/{user_id}/profile")
async def update_profile(user_id: str, data: ProfileUpdate):
    """手动更新用户画像。管理后台或训练服务调用。"""
    updates = []
    params = [user_id]
    idx = 2

    for field, value in data.model_dump(exclude_none=True).items():
        updates.append(f"{field} = ${idx}")
        params.append(value)
        idx += 1

    if not updates:
        raise HTTPException(400, "没有要更新的字段")

    updates.append("updated_at = NOW()")

    async with pool.acquire() as conn:
        await conn.execute(
            f"""INSERT INTO pclaw_user_profiles (user_id) VALUES ($1)
                ON CONFLICT (user_id) DO UPDATE SET {', '.join(updates)}""",
            *params,
        )

    return {"summary": f"用户画像已更新", "user_id": user_id}


@app.get("/api/memory/{user_id}/search")
async def search_memory(user_id: str, q: str, limit: int = 5):
    """基于关键词搜索用户记忆（后续升级为向量语义搜索）。"""
    async with pool.acquire() as conn:
        # 当前使用文本匹配，后续替换为向量检索
        actions = await conn.fetch(
            """SELECT action_type, content, text_content, store_id, created_at
               FROM pclaw_user_actions
               WHERE user_id = $1 AND text_content ILIKE $2
               ORDER BY created_at DESC LIMIT $3""",
            user_id, f"%{q}%", limit,
        )

        summaries = await conn.fetch(
            """SELECT summary, key_topics, store_id, created_at
               FROM pclaw_conversation_summaries
               WHERE user_id = $1 AND summary ILIKE $2
               ORDER BY created_at DESC LIMIT $3""",
            user_id, f"%{q}%", limit,
        )

    return {
        "summary": f"找到 {len(actions)} 条行为记录和 {len(summaries)} 条对话摘要",
        "actions": [dict(a) for a in actions],
        "summaries": [dict(s) for s in summaries],
    }


@app.get("/health")
async def health():
    try:
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        return {"status": "ok", "service": "memory", "db": "connected"}
    except Exception as e:
        return {"status": "degraded", "service": "memory", "db": str(e)}
