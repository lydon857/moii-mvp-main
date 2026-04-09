"""
Langfuse 接入(方案 A)
- 未配置 LANGFUSE_PUBLIC_KEY/SECRET_KEY 时全部 no-op,不影响主链路
- observe 装饰器 + LangChain CallbackHandler + flush 钩子
- 默认 self-host: LANGFUSE_HOST=http://langfuse:3000

用法:
  from tracing import observe, get_lc_callbacks
  @observe(name="router")
  async def router(state): ...
  llm.invoke(msgs, config={"callbacks": get_lc_callbacks()})
"""

from __future__ import annotations

import logging
import os
from functools import wraps
from typing import Any, Callable

logger = logging.getLogger("tracing")

LANGFUSE_HOST = os.getenv("LANGFUSE_HOST", "")
LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "")

_enabled = bool(LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY and LANGFUSE_HOST)
_langfuse = None
_lc_handler = None

if _enabled:
    try:
        from langfuse import Langfuse  # type: ignore
        _langfuse = Langfuse(
            public_key=LANGFUSE_PUBLIC_KEY,
            secret_key=LANGFUSE_SECRET_KEY,
            host=LANGFUSE_HOST,
        )
        logger.info("Langfuse client 已启用 (host=%s)", LANGFUSE_HOST)

        # LangChain CallbackHandler — langfuse 3.x 路径优先,2.x 回退
        try:
            try:
                from langfuse.langchain import CallbackHandler  # type: ignore (3.x)
                _lc_handler = CallbackHandler()
            except ImportError:
                from langfuse.callback import CallbackHandler  # type: ignore (2.x)
                _lc_handler = CallbackHandler(
                    public_key=LANGFUSE_PUBLIC_KEY,
                    secret_key=LANGFUSE_SECRET_KEY,
                    host=LANGFUSE_HOST,
                )
            logger.info("Langfuse LangChain CallbackHandler 已启用")
        except Exception as e:
            logger.warning("Langfuse LangChain CallbackHandler 未启用(降级到 @observe 模式): %s", e)
    except Exception as e:
        logger.warning("Langfuse 初始化失败,降级 no-op: %s", e)
        _enabled = False


def is_enabled() -> bool:
    return _enabled


def get_lc_callbacks() -> list:
    """LangChain invoke 时传入 config={'callbacks': get_lc_callbacks()}"""
    return [_lc_handler] if _lc_handler else []


def observe(name: str | None = None, as_type: str | None = None) -> Callable:
    """节点/工具函数的统一追踪装饰器。Langfuse 未启用时为 no-op。"""
    def decorator(fn: Callable) -> Callable:
        if not _enabled:
            return fn
        try:
            try:
                from langfuse import observe as _lf_observe  # type: ignore (3.x)
            except ImportError:
                from langfuse.decorators import observe as _lf_observe  # type: ignore (2.x)
            return _lf_observe(name=name or fn.__name__, as_type=as_type)(fn)
        except Exception as e:
            logger.warning("observe 装饰失败 %s: %s", fn.__name__, e)
            return fn
    return decorator


async def flush() -> None:
    """关停时把缓冲发出去"""
    if _langfuse:
        try:
            _langfuse.flush()
        except Exception:
            pass
