"""handle_session — 单会话调度协程（极简版核心）。

设计哲学：
- SSE 长连接的生命周期 = 用户上机会话
- 状态全部协程局部（last_pushed_balance），不进 Redis
- 不轮询 client 在线状态；下机由 queryBalance 返 status="1" 自动感知
- 充值后又低，靠 balance > FIRE_THRESHOLD 重置 last_pushed 自然处理

退出条件：
- queryClientUser 返回无人上机 / 异常
- queryBalance 返 status="1"（真下机）
- 协程被 cancel（SSE 连接断开）
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Awaitable, Callable

from core.config import (
    CARE_AREA_PRICES,
    CARE_AREA_PRICE_DEFAULT,
    CARE_BUFFER_MINUTES,
    CARE_FIRE_THRESHOLD_YUAN,
    CARE_RECHECK_INTERVAL_MINUTES,
    CARE_TARGET_YUAN,
)
from engine.tool_registry import execute_tool

from apps.moii.services.care import inspect
from apps.moii.services.care._internal import extract_data as _extract
from apps.moii.services.care.notification import build_notification

logger = logging.getLogger(__name__)


# ── 小工具 ──────────────────────────────────────────────


def _fen2yuan(fen: int) -> float:
    return round((fen or 0) / 100.0, 2)


def _area_price_for(area_name: str) -> float:
    """按 area_name 反查单价。先精确匹配 CARE_AREA_PRICES，再模糊兜底，最后用默认。

    模糊匹配应对上游业务名（"VIP包间(2楼)"、"VIP01"、"电竞A区"）未在配置表里的场景，
    避免直接 fallback 到默认 8 元导致 sleep delay 算偏差。
    """
    name = (area_name or "").strip()
    if not name:
        return CARE_AREA_PRICE_DEFAULT
    if name in CARE_AREA_PRICES:
        return CARE_AREA_PRICES[name]
    # 模糊匹配（按已知区域关键词扫一遍）
    upper = name.upper()
    if "VIP" in upper:
        return CARE_AREA_PRICES.get("VIP区", CARE_AREA_PRICE_DEFAULT)
    if "电竞" in name:
        return CARE_AREA_PRICES.get("电竞区", CARE_AREA_PRICE_DEFAULT)
    if "普通" in name:
        return CARE_AREA_PRICES.get("普通区", CARE_AREA_PRICE_DEFAULT)
    return CARE_AREA_PRICE_DEFAULT


# ── 上游调用封装 ────────────────────────────────────────


async def _fetch_client_user(client_id: str) -> dict | None:
    """调 billing.session（= queryClientUser）。失败返 None。"""
    try:
        result = await execute_tool("billing.session", {"client_id": client_id})
        data = _extract(result)
        if not data:
            return None
        # status 字段在不同包装下：直接的 online_status 或 nested。规范化:
        return {
            "paper_id": data.get("paper_id", "") or "",
            "online_status": data.get("online_status"),
            "area_name": data.get("area_name", "") or "",
            "client_name": data.get("client_name", "") or "",
        }
    except Exception:
        logger.exception("[care_handler] fetch_client_user 异常 client_id=%s", client_id)
        return None


async def _fetch_balance(paper_id: str) -> dict | None:
    """调 billing.balance（= queryBalance）。

    返回 {balance: float, area_name: str, area_id: str, online: bool}；失败返 None。
    """
    try:
        result = await execute_tool("billing.balance", {"paper_id": paper_id})
        data = _extract(result)
        if not data:
            return None
        # billing tool 已经做了分→元转换，total_balance 是元；兼容旧字段。
        # P2#7 防御：金额累加用 float 有 rounding 漂移（0.1+0.2=0.30000000004），
        #   立即 round(2) 截断到分级精度，下游所有比较都基于此。
        #   完全 Decimal 改造跨产品（reply_enhancer 也用 float），跟踪到 follow-up。
        if "total_balance" in data:
            total = round(float(data["total_balance"]), 2)
        else:
            total = round(_fen2yuan(data.get("cash_balance", 0)) + _fen2yuan(data.get("fee_balance", 0)), 2)
        return {
            "balance": total,
            "area_name": data.get("area_name", "") or "",
            "area_id": data.get("area_id", "") or "",
            "online": bool(data.get("online", True)),  # billing tool 失败时已经会返 online=false
        }
    except Exception:
        logger.exception("[care_handler] fetch_balance 异常 paper_id=%s", paper_id)
        return None


# ── 主流程 ──────────────────────────────────────────────


EmitFn = Callable[[dict], Awaitable[None]]


async def handle_session(client_id: str, emit: EmitFn) -> None:
    """单会话调度（生命周期 = SSE 长连接）。

    Args:
        client_id: 桌宠机器号
        emit: async 回调，调它把消息推到 SSE 输出 Queue
    """
    # ─── Step 1: 反查身份 ───
    user = await _fetch_client_user(client_id)
    if user is None:
        msg = "billing.session 调用失败或返回空（可能 client_id 格式不符或上游不可达）"
        logger.info("[care_handler] client_id=%s %s，协程退出", client_id, msg)
        inspect.append_last_error(client_id, msg)
        return
    online_status = user.get("online_status")
    if online_status not in (1, 2):   # 1=上机, 2=挂机（仍消耗）
        msg = f"online_status={online_status}（非在线，需要 1 或 2）"
        logger.info("[care_handler] client_id=%s %s，退出", client_id, msg)
        inspect.append_last_error(client_id, msg)
        return
    paper_id = user["paper_id"]
    if not paper_id:
        msg = "billing.session 返回空 paper_id"
        logger.warning("[care_handler] client_id=%s %s", client_id, msg)
        inspect.append_last_error(client_id, msg)
        return

    # ─── Step 2: 拿初始余额 + area_id ───
    bal = await _fetch_balance(paper_id)
    if bal is None or not bal["online"]:
        msg = "billing.balance 初始查询失败或返回 online=false"
        logger.info("[care_handler] paper_id=%s %s，退出", paper_id, msg)
        inspect.append_last_error(client_id, msg)
        return
    balance: float = bal["balance"]
    area_name: str = bal["area_name"] or user.get("area_name", "")

    inspect.update(
        client_id,
        paper_id=paper_id,
        area_name=area_name,
        last_observed_balance=balance,
        last_observed_at=int(time.time()),
    )
    logger.info(
        "[care_handler] 会话启动 client_id=%s paper_id=%s area=%s balance=%.2f",
        client_id, paper_id, area_name, balance,
    )

    # ─── Step 3: 主循环 ───
    last_pushed: float | None = None
    recheck_sec = CARE_RECHECK_INTERVAL_MINUTES * 60

    while True:
        # 算 sleep delay（带下限保护，防 balance≈0 时疯狂 fire）
        price = _area_price_for(area_name)
        natural_delay = (balance - CARE_TARGET_YUAN) / price * 3600 - CARE_BUFFER_MINUTES * 60
        delay = max(recheck_sec, natural_delay)
        next_check_at = int(time.time()) + int(delay)
        inspect.update(client_id, next_check_at_estimate=next_check_at)
        logger.info(
            "[care_handler] paper_id=%s sleep %.0fs (next_check ≈ %s) balance=%.2f",
            paper_id, delay, time.strftime("%H:%M:%S", time.localtime(next_check_at)), balance,
        )

        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            logger.info("[care_handler] paper_id=%s 协程被 cancel", paper_id)
            raise

        # 复查
        bal = await _fetch_balance(paper_id)
        if bal is None or not bal["online"]:
            msg = "billing.balance 复查失败或返回 online=false（用户下机）"
            logger.info("[care_handler] paper_id=%s %s → 退出协程", paper_id, msg)
            inspect.append_last_error(client_id, msg)
            return
        balance = bal["balance"]
        area_name = bal["area_name"] or area_name
        inspect.update(
            client_id,
            last_observed_balance=balance,
            last_observed_at=int(time.time()),
        )

        # 决策
        if balance > CARE_FIRE_THRESHOLD_YUAN:
            # 比阈值高 → 充值过 → 重置状态，回循环
            if last_pushed is not None:
                logger.info(
                    "[care_handler] paper_id=%s balance=%.2f > %s → 视为充值过，重置 last_pushed",
                    paper_id, balance, CARE_FIRE_THRESHOLD_YUAN,
                )
            last_pushed = None
            inspect.update(client_id, last_pushed_balance=None)
            continue

        # 余额仍低
        if last_pushed is None:
            # 第一次到点 → 推送
            try:
                payload = await build_notification(paper_id, balance, area_name)
                await emit(payload)
                last_pushed = balance
                inspect.update(client_id, last_pushed_balance=balance)
                logger.info(
                    "[care_handler] paper_id=%s 已推送 balance=%.2f packages=%d",
                    paper_id, balance, len(payload.get("packages", [])),
                )
            except Exception:
                logger.exception("[care_handler] paper_id=%s 推送失败，下次循环重试", paper_id)
        else:
            logger.debug(
                "[care_handler] paper_id=%s 已推过 last_pushed=%.2f，等用户充值",
                paper_id, last_pushed,
            )

        # 等用户充值（推送后/已推过都进等待）
        try:
            await asyncio.sleep(recheck_sec)
        except asyncio.CancelledError:
            raise
