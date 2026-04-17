"""
节点中间件框架
借鉴 Claude Code 的生命周期钩子：before/after/on_error
为每个 LangGraph 节点提供统一的日志、计时、状态校验
"""

from __future__ import annotations

import logging
import time
from functools import wraps
from typing import Callable, Awaitable

logger = logging.getLogger("middleware")


def with_logging(node_name: str):
    """节点日志 + 计时 + Langfuse 追踪中间件"""
    from core.tracing import observe

    def decorator(fn: Callable[..., Awaitable[dict]]):
        fn = observe(name=f"node:{node_name}")(fn)

        @wraps(fn)
        async def wrapper(state: dict) -> dict:
            start = time.monotonic()
            logger.info(f"[{node_name}] 开始")
            try:
                result = await fn(state)
                elapsed = time.monotonic() - start
                # 摘要日志
                summary_parts = []
                if "intent" in result:
                    summary_parts.append(f"intent={result['intent']}")
                if "confidence" in result:
                    summary_parts.append(f"conf={result['confidence']:.2f}")
                if "paper_id" in result:
                    summary_parts.append(f"card={'✓' if result['paper_id'] else '✗'}")
                if "agent_results" in result:
                    summary_parts.append(f"agents={len(result['agent_results'])}")
                if "response" in result:
                    summary_parts.append(f"resp={len(result['response'])}字")
                summary = " ".join(summary_parts) or "done"
                logger.info(f"[{node_name}] 完成 ({elapsed:.1f}s) {summary}")
                return result
            except Exception as e:
                elapsed = time.monotonic() - start
                logger.error(f"[{node_name}] 失败 ({elapsed:.1f}s): {type(e).__name__}: {e}")
                raise
        return wrapper
    return decorator


def validate_state(*required_fields: str):
    """状态校验中间件 — 节点执行前检查必填字段"""
    def decorator(fn: Callable[..., Awaitable[dict]]):
        @wraps(fn)
        async def wrapper(state: dict) -> dict:
            missing = [f for f in required_fields if not state.get(f)]
            if missing:
                logger.warning(f"[{fn.__name__}] 状态缺失字段: {missing}")
            return await fn(state)
        return wrapper
    return decorator
