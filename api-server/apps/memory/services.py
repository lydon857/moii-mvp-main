"""memory 业务逻辑 — summary 构造 / 自动学习 / 会话画像回写。

handler 只拿 conn + 参数调 service；service 调 repository；repository 只跑 SQL。
"""
from __future__ import annotations

import logging
import re
from typing import Any

import asyncpg

from . import repository as repo
from .learn_patterns import (
    DRINK_KEYWORDS,
    FOOD_KEYWORDS,
    FOOD_PATTERNS,
    GAME_PATTERNS,
)

logger = logging.getLogger("memory")


# ── summary ──────────────────────────────────────────────
def build_memory_summary(
    user: dict,
    profile: dict | None,
    last_session: dict | None,
) -> str:
    """把用户 + 画像 + 上次会话拼成一句自然语言，供 Agent 注入 prompt。"""
    parts: list[str] = []

    visits = user.get("total_visits", 0)
    if visits <= 1:
        parts.append("新客户，第一次来")
    elif visits > 30:
        parts.append(f"老客户，来过{visits}次")
    else:
        parts.append(f"来过{visits}次")

    if profile:
        _append_game_parts(profile, parts)
        _append_food_parts(profile, parts)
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


def _append_game_parts(profile: dict, parts: list[str]) -> None:
    games = profile.get("favorite_games") or []
    if games:
        parts.append(f"常玩：{', '.join(games[:3])}")


def _append_food_parts(profile: dict, parts: list[str]) -> None:
    foods = profile.get("favorite_food") or []
    if not foods:
        return
    drinks = [f for f in foods if f in DRINK_KEYWORDS]
    fine_foods = [f for f in foods if f in FOOD_KEYWORDS]
    other = [f for f in foods if f not in DRINK_KEYWORDS and f not in FOOD_KEYWORDS]
    if drinks:
        parts.append(f"常喝：{', '.join(drinks[:3])}")
    if fine_foods:
        parts.append(f"常吃：{', '.join(fine_foods[:3])}")
    if other:
        parts.append(f"还喜欢：{', '.join(other[:2])}")


# ── 自动画像学习 ─────────────────────────────────────────
_GROUP_SIZE_PATTERN = re.compile(r"(\d)[个人].*朋友|和(\d)个|(\d)人.*开黑")


def extract_games(text: str, current: list[str]) -> list[str]:
    found: list[str] = []
    for pattern, name in GAME_PATTERNS.items():
        if re.search(pattern, text, re.IGNORECASE) and name not in current:
            found.append(name)
    return found


def extract_foods(text: str, current: list[str]) -> list[str]:
    found: list[str] = []
    for pattern, name in FOOD_PATTERNS.items():
        if re.search(pattern, text, re.IGNORECASE) and name not in current:
            found.append(name)
    return found


def extract_group_size(text: str) -> int | None:
    m = _GROUP_SIZE_PATTERN.search(text)
    if not m:
        return None
    n = int(m.group(1) or m.group(2) or m.group(3))
    return n + 1


def detect_overnight(text: str) -> bool:
    return "通宵" in text or "包夜" in text


async def auto_learn_session(
    conn: asyncpg.Connection, session_id: int, paper_id: str
) -> dict | None:
    """从本次会话消息里抽画像字段，落库，并生成 session.summary。"""
    msgs = await repo.list_session_messages(conn, session_id)
    if not msgs:
        return None

    all_text = " ".join(m["content"] for m in msgs)
    human_text = " ".join(m["content"] for m in msgs if m["role"] == "human")
    intents = list({m["intent"] for m in msgs if m["intent"]})

    current = await repo.get_profile_arrays(conn, paper_id) or {}
    current_games = list(current.get("favorite_games") or [])
    current_food = list(current.get("favorite_food") or [])

    learned: dict[str, Any] = {}

    games_found = extract_games(all_text, current_games)
    if games_found:
        learned["favorite_games"] = games_found

    food_found = extract_foods(human_text, current_food)
    if food_found:
        learned["favorite_food"] = food_found

    if detect_overnight(human_text):
        learned["preferred_time"] = "overnight"

    group_size = extract_group_size(human_text)
    if group_size is not None:
        learned["avg_group_size"] = group_size

    await _apply_learned(conn, paper_id, learned)

    summary = _build_session_summary(learned, intents)
    await repo.close_session_with_summary(
        conn,
        session_id=session_id,
        summary=summary,
        key_topics=intents,
        learned=learned,
    )

    return {
        "session_id": session_id,
        "paper_id": paper_id,
        "learned": learned,
        "summary": summary,
    }


async def _apply_learned(
    conn: asyncpg.Connection, paper_id: str, learned: dict[str, Any]
) -> None:
    if not learned:
        return
    for game in learned.get("favorite_games", []):
        await repo.append_favorite_game(conn, paper_id, game)
    for food in learned.get("favorite_food", []):
        await repo.append_favorite_food(conn, paper_id, food)
    if "preferred_time" in learned:
        await repo.set_profile_field(
            conn, paper_id, "preferred_time", learned["preferred_time"]
        )
    if "avg_group_size" in learned:
        await repo.set_profile_field(
            conn, paper_id, "avg_group_size", learned["avg_group_size"]
        )


def _build_session_summary(learned: dict[str, Any], intents: list[str]) -> str:
    parts: list[str] = []
    games = learned.get("favorite_games") or []
    foods = learned.get("favorite_food") or []
    if games:
        parts.append(f"聊了{'/'.join(games)}")
    if foods:
        parts.append(f"点了{'/'.join(foods)}")
    if "billing" in intents:
        parts.append("查了余额")
    if "fault" in intents:
        parts.append("报了障")
    return "；".join(parts) if parts else "闲聊"


# ── 会话结束时 learned_preferences 落画像 ───────────────
async def apply_session_end_learnings(
    conn: asyncpg.Connection, session_id: int, prefs: dict
) -> None:
    """end_session 传来的 learned_preferences 回写 user_profiles。"""
    if not prefs:
        return
    paper_id = await repo.get_session_paper_id(conn, session_id)
    if not paper_id:
        return
    if prefs.get("preferred_zone"):
        await repo.set_profile_field(
            conn, paper_id, "preferred_zone", prefs["preferred_zone"]
        )
    if prefs.get("group_size"):
        await repo.set_profile_field(
            conn, paper_id, "avg_group_size", prefs["group_size"]
        )


# ── save_action 时同步画像 ──────────────────────────────
async def apply_action_to_profile(
    conn: asyncpg.Connection, paper_id: str, action_type: str, content: dict
) -> None:
    if action_type == "game_play" and content.get("game"):
        await repo.append_favorite_game(conn, paper_id, content["game"])
    elif action_type == "order" and content.get("item"):
        await repo.append_favorite_food(conn, paper_id, content["item"])
