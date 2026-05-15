"""
回复增强器 — 衍生计算 + 结构化输出
从工具结果 + 画像 + 时间生成 facts / suggestions / features

不做决策，只产生候选。决策由 decision_engine 裁决。
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from dataclasses import dataclass, field
from typing import Any

from core.config import CARE_AREA_PRICES, CARE_AREA_PRICE_DEFAULT
from engine.decision_engine import Suggestion

logger = logging.getLogger("enhancer")


@dataclass
class EnhancerOutput:
    facts: dict = field(default_factory=dict)
    suggestions: list[Suggestion] = field(default_factory=list)
    profile: dict = field(default_factory=dict)
    features: dict = field(default_factory=dict)


# ── 画像解析 ──────────────────────────────────────────

def _parse_profile(user_memory: str) -> dict:
    """从 user_memory 文本中提取结构化画像"""
    profile = {"games": [], "drinks": [], "visit_count": 0, "is_regular": False, "last_updated": None}

    if not user_memory:
        return profile

    # 来过N次
    m = re.search(r"来过(\d+)次", user_memory)
    if m:
        profile["visit_count"] = int(m.group(1))
        profile["is_regular"] = profile["visit_count"] > 10

    # 常玩
    m = re.search(r"常玩[：:]\s*(.+?)(?:[；;]|$)", user_memory)
    if m:
        profile["games"] = [g.strip() for g in m.group(1).split(",") if g.strip()]

    # 爱吃喝（区分饮品和食品）
    DRINK_ITEMS = {"可乐", "红牛", "雪碧", "奶茶", "咖啡", "矿泉水", "果汁", "冰茶"}
    FOOD_ITEMS = {"泡面", "薯片", "辣条", "炒饭", "汉堡", "热狗", "鸡翅"}
    m = re.search(r"爱吃喝[：:]\s*(.+?)(?:[；;]|$)", user_memory)
    if m:
        items = [d.strip() for d in m.group(1).split(",") if d.strip()]
        profile["drinks"] = [i for i in items if i in DRINK_ITEMS]
        profile["foods"] = [i for i in items if i in FOOD_ITEMS]
        if not profile["drinks"] and not profile["foods"]:
            profile["drinks"] = items  # 无法区分时全部归为 drinks

    return profile


def _compute_features(balance: float | None, hour: int, is_online: bool, profile: dict) -> dict:
    """状态机只输出 features，不做决策"""
    return {
        "is_offline": not is_online,
        "is_low_balance": balance is not None and balance < 30,
        "is_night": 21 <= hour or hour < 6,
        "is_idle": False,  # 需要 last_action_time，当前暂不实现
        "is_regular": profile.get("is_regular", False),
        "is_profile_stale": False,  # 需要 profile_updated_at，当前暂不实现
    }


# ── 各场景增强 ────────────────────────────────────────

def _enhance_billing(tool_results: list, profile: dict, hour: int) -> tuple[dict, list[Suggestion]]:
    """billing 场景增强"""
    facts = {}
    suggestions = []

    # 从 tool_results 提取余额数据
    for tc in tool_results:
        data = tc.get("result", {}).get("data", {})
        if tc.get("tool") == "billing.balance" and data:
            online = data.get("online", True)
            # 不在线 → 跳过增强，core_answer 已包含"不在线"提示
            if not online:
                break
            balance = data.get("total_balance") or data.get("fee_balance", 0)
            area = data.get("area_name", "电竞区")

            # P2#10：单源 of truth — 引用 core.config.CARE_AREA_PRICES，
            # 与 services/care/handler.py:_area_price_for 完全一致，避免漂移
            area_price = CARE_AREA_PRICES.get(area, CARE_AREA_PRICE_DEFAULT)

            remaining_hours = round(balance / area_price, 1) if area_price > 0 else 0

            # 时间描述（直观 > 数字）
            end_hour = hour + remaining_hours
            if remaining_hours > 12:
                time_desc = "够玩一整天"
            elif end_hour > 24:
                time_desc = f"能玩到明早{int(end_hour % 24)}点"
            elif remaining_hours >= 1:
                time_desc = f"还能玩{remaining_hours:.0f}小时左右"
            else:
                time_desc = f"只够再玩{int(remaining_hours * 60)}分钟了"

            facts = {
                "balance": balance,
                "remaining_hours": remaining_hours,
                "time_desc": time_desc,
                "area": area,
                "area_price": area_price,
                "online": online,
                "loyalty_tag": "老伙计" if profile.get("is_regular") else "",
            }

            # 候选建议
            if balance < 30:
                suggestions.append(Suggestion(
                    id="recharge_100_20", type="recharge", group="money",
                    base_priority=0.9, reason="low_balance", detail="充100送20", is_money=True,
                ))
            elif balance < 100:
                suggestions.append(Suggestion(
                    id="recharge_100_20", type="recharge", group="money",
                    base_priority=0.5, reason="medium_balance", detail="充100送20", is_money=True,
                ))

            if hour >= 21 and balance >= 45:
                suggestions.append(Suggestion(
                    id="all_night_45", type="all_night", group="money",
                    base_priority=0.7, reason="time_after_21", detail="通宵场45元", is_money=True,
                ))

            if profile.get("games"):
                game = profile["games"][0]
                suggestions.append(Suggestion(
                    id=f"continue_{game}", type="continue_game", group="entertainment",
                    base_priority=0.5, reason="profile_match", detail=game,
                ))
            break

    return facts, suggestions


def _enhance_game(tool_results: list, profile: dict, hour: int) -> tuple[dict, list[Suggestion]]:
    """game 场景增强"""
    facts = {}
    suggestions = []

    if profile.get("drinks"):
        drink = profile["drinks"][0]
        suggestions.append(Suggestion(
            id=f"pair_{drink}", type="pair_drink", group="consumption",
            base_priority=0.55, reason="profile_match", detail=drink,
        ))

    if hour >= 22:
        suggestions.append(Suggestion(
            id="overnight_tip", type="overnight_game", group="entertainment",
            base_priority=0.3, reason="late_night", detail="通宵耐玩",
        ))

    return facts, suggestions


def _enhance_food(tool_results: list, profile: dict) -> tuple[dict, list[Suggestion]]:
    """food 场景增强"""
    facts = {}
    suggestions = []

    if profile.get("drinks"):
        drink = profile["drinks"][0]
        suggestions.append(Suggestion(
            id=f"fav_{drink}", type="suggest_favorite", group="consumption",
            base_priority=0.55, reason="profile_match", detail=drink,
        ))

    return facts, suggestions


def _enhance_faq(tool_results: list, user_message: str, hour: int) -> tuple[dict, list[Suggestion]]:
    """faq 场景增强"""
    facts = {}
    suggestions = []

    msg = user_message.lower()
    if ("通宵" in msg or "包夜" in msg) and hour >= 20:
        suggestions.append(Suggestion(
            id="night_info", type="all_night_info", group="money",
            base_priority=0.5, reason="faq_night", detail="通宵场22:00开始", is_money=True,
        ))

    if "办卡" in msg or "开卡" in msg:
        suggestions.append(Suggestion(
            id="card_promo", type="recharge_promo", group="money",
            base_priority=0.4, reason="faq_card", detail="充100送20", is_money=True,
        ))

    return facts, suggestions


# ── 主入口 ────────────────────────────────────────────

def enhance(
    intent: str,
    tool_results: list[dict],
    user_memory: str,
    user_message: str = "",
) -> EnhancerOutput:
    """
    增强器主入口。
    输入工具结果 + 画像 + 意图，输出结构化的 facts + suggestions + profile + features。
    """
    hour = datetime.now().hour
    profile = _parse_profile(user_memory)

    # 提取在线状态和余额（从 tool_results）
    balance = None
    is_online = True
    for tc in tool_results:
        data = tc.get("result", {}).get("data", {})
        if data.get("total_balance") is not None:
            balance = data["total_balance"]
        if data.get("online") is False:
            is_online = False

    features = _compute_features(balance, hour, is_online, profile)

    # 按意图增强
    if intent == "billing":
        facts, suggestions = _enhance_billing(tool_results, profile, hour)
    elif intent == "game":
        facts, suggestions = _enhance_game(tool_results, profile, hour)
    elif intent == "food":
        facts, suggestions = _enhance_food(tool_results, profile)
    elif intent == "faq":
        facts, suggestions = _enhance_faq(tool_results, user_message, hour)
    else:
        facts, suggestions = {}, []

    return EnhancerOutput(
        facts=facts,
        suggestions=suggestions,
        profile=profile,
        features=features,
    )
