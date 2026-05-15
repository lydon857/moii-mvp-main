"""build_notification — 调上游拿套餐/流水 + 拼成 care_notification payload。"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from engine.tool_registry import execute_tool

from apps.moii.services.care._internal import extract_data as _extract
from apps.moii.services.care.messages import build_text
from apps.moii.services.care.recommend import match_packages

logger = logging.getLogger(__name__)


async def fetch_packages(paper_id: str) -> list[dict[str, Any]]:
    """调 billing.package。失败返 []。"""
    try:
        result = await execute_tool("billing.package", {"paper_id": paper_id})
        data = _extract(result)
        packages = data.get("data") if isinstance(data, dict) else None
        return packages if isinstance(packages, list) else []
    except Exception:
        logger.exception("[care_notification] fetch packages 失败 paper_id=%s", paper_id)
        return []


async def fetch_consume_30d(paper_id: str) -> list[dict[str, Any]]:
    """调 billing.consume 拿近 30 天流水。失败返 []。"""
    try:
        result = await execute_tool(
            "billing.consume", {"paper_id": paper_id, "days": 30, "limit": 50},
        )
        data = _extract(result)
        records = data.get("data") if isinstance(data, dict) else None
        return records if isinstance(records, list) else []
    except Exception:
        logger.exception("[care_notification] fetch consume 失败 paper_id=%s", paper_id)
        return []


async def build_notification(
    paper_id: str, balance: float, area_name: str,
) -> dict[str, Any]:
    """组装一条 care_notification payload。"""
    packages = await fetch_packages(paper_id)
    consume_30d = await fetch_consume_30d(paper_id)
    matched = match_packages(balance, consume_30d, packages)
    return {
        "id": uuid.uuid4().hex,
        "created_at": int(time.time()),
        "type": "care_low_balance",
        "text": build_text(balance, matched),
        "packages": matched,
        "facts": {"current_balance": balance, "area": area_name},
    }
