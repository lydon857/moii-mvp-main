"""bot8p 工具层共享工具函数。"""

from __future__ import annotations

from typing import Any

from core.config import UPSTREAM_AUTH_USERNAME
from engine.tool_registry import BusinessError


def site_id() -> str:
    """获取当前部署的 site_id，未配置时抛 BusinessError。"""
    sid = (UPSTREAM_AUTH_USERNAME or "").strip()
    if not sid:
        raise BusinessError(
            "部署未配置 UPSTREAM_AUTH_USERNAME (= site_id)，无法调用上游接口",
            tool_name="bot8p",
        )
    return sid


def fen_to_yuan(v: Any) -> str:
    """分单位金额转元字符串，异常值原样返回。"""
    try:
        return f"{int(v) / 100:.2f}元"
    except (TypeError, ValueError):
        return str(v)
