"""
Agent 动态注册表
借鉴 Claude Code 命令注册表模式：装饰器注册 + 自动发现
新增 Agent 只需在 agents/ 目录下创建文件，用 @register_agent 装饰即可
"""

from __future__ import annotations

from typing import Callable, Awaitable

# ── 注册表 ────────────────────────────────────────────
AGENT_REGISTRY: dict[str, Callable] = {}


def register_agent(intent: str):
    """Agent 注册装饰器"""
    def decorator(fn: Callable[..., Awaitable[dict]]):
        AGENT_REGISTRY[intent] = fn
        return fn
    return decorator


def get_agent(intent: str) -> Callable | None:
    return AGENT_REGISTRY.get(intent)


# ── 导入各 Agent 模块，触发注册 ──
from agents.billing import billing_agent
from agents.fault import fault_agent
from agents.food import food_agent
from agents.game import game_agent
from agents.faq import faq_agent

__all__ = [
    "register_agent",
    "get_agent",
    "AGENT_REGISTRY",
    "billing_agent",
    "fault_agent",
    "food_agent",
    "game_agent",
    "faq_agent",
]
