"""care_simple 套餐推荐规则。

规则：按"近 30 天单次最大充值额"分档，给 1-2 档建议。
- 无历史：默认档（充100送20）
- < 150：日常档
- 150-299：中等档（推荐 200，备用 100）
- ≥ 300：高频档（推荐 300，备用 100）

实际套餐名/优惠从 ``billing.package`` 拿；若上游没有完全匹配的档位，按 ``amount``
取最近的。详见方案 §决策 5。
"""

from __future__ import annotations

import logging
from typing import Any, Iterable

logger = logging.getLogger(__name__)

# 默认档位（上游 billing.package 不可用时的兜底文案）
_FALLBACK_DEFAULT = {"name": "充100送20", "amount": 100}
_FALLBACK_DAILY = {"name": "充100送20", "amount": 100}
_FALLBACK_MEDIUM = {"name": "充200送50", "amount": 200}
_FALLBACK_HEAVY = {"name": "充300送80", "amount": 300}


def _max_recharge_amount(consume_30d: Iterable[dict[str, Any]] | None) -> float | None:
    """从近 30 天流水中取充值类型的最大金额。无记录返 None。"""
    if not consume_30d:
        return None
    amounts: list[float] = []
    for r in consume_30d:
        if not isinstance(r, dict):
            continue
        # 兼容多种 type 写法 + 金额字段
        rtype = (r.get("type") or r.get("busi_type") or "").lower()
        if rtype not in ("recharge", "充值", "topup", "deposit"):
            continue
        amt = r.get("amount") or r.get("money") or r.get("fee")
        try:
            # P2#7 防御性 round(2)：避免 float 累加漂移影响档位判断
            amounts.append(round(float(amt), 2))
        except (TypeError, ValueError):
            continue
    if not amounts:
        return None
    return max(amounts)


def _nearest_package(amount: int, packages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """按金额取最近的可选套餐。

    比较字段优先级 ``amount`` > ``money`` > ``price`` > ``recharge``，统一转 float。
    """
    if not packages:
        return None
    best: tuple[float, dict[str, Any]] | None = None
    for p in packages:
        if not isinstance(p, dict):
            continue
        amt_raw = (
            p.get("amount") or p.get("money") or p.get("price") or p.get("recharge")
        )
        try:
            amt = float(amt_raw)
        except (TypeError, ValueError):
            continue
        diff = abs(amt - amount)
        if best is None or diff < best[0]:
            best = (diff, p)
    return best[1] if best else None


def _normalize_package(raw: dict[str, Any] | None, fallback: dict[str, Any], reason: str) -> dict[str, Any]:
    """把上游套餐归一化成 ``{name, amount, reason}``；上游空则用 fallback。"""
    if not raw:
        return {**fallback, "reason": reason}
    # 上游名字段优先 name > package_name > title
    name = raw.get("name") or raw.get("package_name") or raw.get("title") or fallback["name"]
    amt_raw = raw.get("amount") or raw.get("money") or raw.get("price") or fallback["amount"]
    try:
        amt = int(float(amt_raw))
    except (TypeError, ValueError):
        amt = fallback["amount"]
    return {"name": str(name), "amount": amt, "reason": reason}


def match_packages(
    balance: float,
    consume_30d: list[dict[str, Any]] | None,
    packages: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """返回 1-2 档建议，每档含 ``name`` / ``amount`` / ``reason``。"""
    packages = packages or []
    max_amt = _max_recharge_amount(consume_30d)

    if max_amt is None:
        # 无历史 → 单档：充100送20（新会员推荐）
        primary = _nearest_package(_FALLBACK_DEFAULT["amount"], packages)
        return [_normalize_package(primary, _FALLBACK_DEFAULT, "新会员推荐")]

    if max_amt < 150:
        # 日常档
        primary = _nearest_package(_FALLBACK_DAILY["amount"], packages)
        return [_normalize_package(primary, _FALLBACK_DAILY, "日常档")]

    if max_amt < 300:
        # 中等档 → 主推 200，备用 100
        p1 = _nearest_package(_FALLBACK_MEDIUM["amount"], packages)
        p2 = _nearest_package(_FALLBACK_DAILY["amount"], packages)
        return [
            _normalize_package(p1, _FALLBACK_MEDIUM, "你常充档位"),
            _normalize_package(p2, _FALLBACK_DAILY, "灵活小档"),
        ]

    # 高频档 → 主推 300，备用 100
    p1 = _nearest_package(_FALLBACK_HEAVY["amount"], packages)
    p2 = _nearest_package(_FALLBACK_DAILY["amount"], packages)
    return [
        _normalize_package(p1, _FALLBACK_HEAVY, "你常充档位"),
        _normalize_package(p2, _FALLBACK_DAILY, "应急小档"),
    ]
