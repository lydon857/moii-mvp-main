"""
MOII 用户画像服务 — 独立 moii 数据库
功能：用户初始化、画像读写、行为记录、会话管理
后续支持：门店本地 ↔ 云端总控 同步（sync_version）

布局：
- main.py           — app + routes + lifespan + auto-learn 后台任务（你在看）
- schema.py         — moii 库 DDL（ensure_moii_schema 幂等建表）
- schemas.py        — pydantic 请求模型
- repository.py     — 所有 DB 查询
- services.py       — summary 构造 + 自动画像学习
- learn_patterns.py — 游戏/饮食正则
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime

import asyncpg
from fastapi import Depends, FastAPI, HTTPException

from core.app_factory import create_app
from core.db import create_pool, ensure_database
from core.dependencies import get_pool
from core.health import add_health_endpoint

from . import repository as repo
from . import services
from .schema import ensure_moii_schema
from .schemas import ActionInput, ProfileUpdate, SessionEndInput, UserInitRequest

logger = logging.getLogger("auto-learn")

MEMORY_DB_NAME = os.getenv("DB_NAME", "moii")
AUTO_LEARN_INTERVAL = int(os.getenv("AUTO_LEARN_INTERVAL", 300))
AUTO_LEARN_IDLE = int(os.getenv("AUTO_LEARN_IDLE", 300))

_MACHINE_RE = re.compile(r"(?:PC|VIP)\d{1,5}", re.IGNORECASE)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ensure_database(MEMORY_DB_NAME)
    app.state.pool = await create_pool(db_name=MEMORY_DB_NAME)
    async with app.state.pool.acquire() as conn:
        await ensure_moii_schema(conn)
    task = asyncio.create_task(_auto_learn_loop(app.state.pool))
    yield
    task.cancel()
    await app.state.pool.close()


app = create_app(
    title="MOII 用户画像服务",
    description="独立 moii 数据库，跨店用户画像+行为记录+会话管理",
    version="v2.0.0",
    lifespan=lifespan,
    cors=True,
)
add_health_endpoint(
    app, service="user-profile", has_db=True, db_name=MEMORY_DB_NAME
)


def _iso_row(row: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in row.items()}


# ── API 端点 ──────────────────────────────────────────

@app.post("/api/user/init", operation_id="user_init")
async def init_user(req: UserInitRequest, pool: asyncpg.Pool = Depends(get_pool)):
    """
    用户初始化。顾客打开 AI 助手时调用。
    - paper_id 存在 → 更新访问记录，加载画像
    - paper_id 不存在 → 创建用户 + 空画像
    - 10 分钟内同 paper_id 活跃会话 → 复用
    """
    async with pool.acquire() as conn:
        user = await repo.get_user(conn, req.paper_id)
        active_session = await repo.find_active_session(conn, req.paper_id)
        is_continuation = active_session is not None

        if not user:
            await repo.create_user(
                conn,
                paper_id=req.paper_id,
                user_name=req.user_name,
                sex=req.sex,
                account_level=req.account_level,
                site_id=req.site_id,
                store_name=req.store_name,
            )
            is_new = True
            user = await repo.get_user(conn, req.paper_id)
        else:
            if is_continuation:
                await repo.touch_last_seen(conn, req.paper_id)
            else:
                await repo.record_new_visit(
                    conn,
                    paper_id=req.paper_id,
                    site_id=req.site_id,
                    store_name=req.store_name,
                    user_name=req.user_name,
                )
            is_new = False
            user = await repo.get_user(conn, req.paper_id)

        profile = await repo.get_profile(conn, req.paper_id)
        last_session = await repo.latest_session_for_memory(conn, req.paper_id)

        if active_session:
            session_id = active_session["id"]
        else:
            session_id = await repo.create_session(
                conn,
                paper_id=req.paper_id,
                site_id=req.site_id,
                store_name=req.store_name,
                machine_id=req.machine_id,
            )

    user_memory = services.build_memory_summary(user, profile, last_session)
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
async def get_user(paper_id: str, pool: asyncpg.Pool = Depends(get_pool)):
    """获取用户完整信息+画像+最近会话。"""
    async with pool.acquire() as conn:
        user = await repo.get_user(conn, paper_id)
        if not user:
            return {"summary": "用户不存在", "paper_id": paper_id, "found": False}

        profile = await repo.get_profile(conn, paper_id)
        sessions = await repo.list_recent_sessions(conn, paper_id)
        recent_actions = await repo.list_recent_actions(conn, paper_id)

    last_session = sessions[0] if sessions else None
    user_memory = services.build_memory_summary(user, profile, last_session)

    return {
        "summary": user_memory,
        "paper_id": paper_id,
        "found": True,
        "user": _iso_row(user),
        "profile": dict(profile) if profile else None,
        "recent_sessions": [_iso_row(s) for s in sessions],
        "recent_actions": [_iso_row(a) for a in recent_actions],
    }


@app.post("/api/user/{paper_id}/action", operation_id="save_action")
async def save_action(
    paper_id: str, action: ActionInput, pool: asyncpg.Pool = Depends(get_pool)
):
    """记录用户行为。Agent 完成操作后调用。"""
    async with pool.acquire() as conn:
        action_id = await repo.insert_action(
            conn,
            paper_id=paper_id,
            site_id=action.site_id,
            session_id=action.session_id,
            action_type=action.action_type,
            content=action.content,
            text_content=action.text_content,
        )
        await services.apply_action_to_profile(
            conn, paper_id, action.action_type, action.content
        )
        if action.session_id:
            await repo.incr_session_messages(conn, action.session_id)

    return {"summary": f"已记录{action.action_type}行为", "action_id": action_id}


@app.post("/api/session/{session_id}/end", operation_id="end_session")
async def end_session(
    session_id: int, data: SessionEndInput, pool: asyncpg.Pool = Depends(get_pool)
):
    """结束会话。对话结束时调用，保存摘要+更新画像。"""
    async with pool.acquire() as conn:
        await repo.close_session_with_summary(
            conn,
            session_id=session_id,
            summary=data.summary,
            key_topics=data.key_topics,
            learned=data.learned_preferences,
        )
        await services.apply_session_end_learnings(
            conn, session_id, data.learned_preferences
        )

    return {"summary": "会话已结束", "session_id": session_id}


@app.put("/api/user/{paper_id}/profile", operation_id="update_profile")
async def update_profile(
    paper_id: str, data: ProfileUpdate, pool: asyncpg.Pool = Depends(get_pool)
):
    """手动更新用户画像。"""
    fields = data.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(400, "没有要更新的字段")

    async with pool.acquire() as conn:
        await repo.update_profile_fields(conn, paper_id, fields)

    return {"summary": "画像已更新", "paper_id": paper_id}


@app.post("/api/learn/by-machine/{machine_id}", operation_id="learn_by_machine")
async def learn_by_machine(
    machine_id: str, pool: asyncpg.Pool = Depends(get_pool)
):
    """
    前端关闭聊天窗口时调用，只需传 machine_id。
    通过 user_sessions.machine_id 找到活跃会话并触发画像学习。
    """
    if not _MACHINE_RE.fullmatch(machine_id):
        return {"summary": "机器号格式不对", "machine_id": machine_id}

    async with pool.acquire() as conn:
        session = await repo.find_active_session_by_machine(conn, machine_id.upper())
        if not session:
            return {"summary": "无活跃会话", "machine_id": machine_id}

        result = await services.auto_learn_session(
            conn, session["id"], session["paper_id"]
        )
        return result or {"summary": "无对话记录", "machine_id": machine_id}


@app.post("/api/session/{session_id}/learn", operation_id="learn_session")
async def learn_session(
    session_id: int, pool: asyncpg.Pool = Depends(get_pool)
):
    """
    前端主动触发画像学习。
    desktop-pet 关闭聊天窗口 / webapp-conversation 页面离开时调用。
    """
    async with pool.acquire() as conn:
        session = await repo.get_session(conn, session_id)
        if not session:
            return {"error": "会话不存在", "session_id": session_id}
        if session["ended_at"]:
            return {"summary": "会话已结束，无需重复学习", "session_id": session_id}

        result = await services.auto_learn_session(
            conn, session_id, session["paper_id"]
        )
        return result or {"summary": "无对话记录", "session_id": session_id}


# ── 后台自动学习循环 ─────────────────────────────────────
async def _auto_learn_loop(pool: asyncpg.Pool) -> None:
    """后台定时扫描空闲会话，自动触发画像学习。"""
    await asyncio.sleep(10)
    while True:
        try:
            async with pool.acquire() as conn:
                idle_sessions = await repo.find_idle_sessions(
                    conn, AUTO_LEARN_IDLE, limit=10
                )
                for s in idle_sessions:
                    try:
                        result = await services.auto_learn_session(
                            conn, s["id"], s["paper_id"]
                        )
                        if result and result["learned"]:
                            logger.info(
                                "自动学习: session=%s paper=%s learned=%s",
                                s["id"], s["paper_id"], result["learned"],
                            )
                        else:
                            await repo.close_empty_session(conn, s["id"])
                    except Exception:
                        logger.warning(
                            "自动学习 session %s 失败", s["id"], exc_info=True
                        )
        except Exception:
            logger.warning("自动学习循环异常", exc_info=True)

        await asyncio.sleep(AUTO_LEARN_INTERVAL)
