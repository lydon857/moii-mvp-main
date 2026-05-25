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
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable, Iterator

logger = logging.getLogger("tracing")

LANGFUSE_HOST = os.getenv("LANGFUSE_HOST", "")
LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "")

_enabled = bool(LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY and LANGFUSE_HOST)
_langfuse = None
_lc_handler = None

if _enabled:
    try:
        from langfuse import Langfuse
        _langfuse = Langfuse(
            public_key=LANGFUSE_PUBLIC_KEY,
            secret_key=LANGFUSE_SECRET_KEY,
            host=LANGFUSE_HOST,
        )
        logger.info("Langfuse client 已启用 (host=%s)", LANGFUSE_HOST)

        # LangChain CallbackHandler — langfuse 3.x 路径优先,2.x 回退
        try:
            try:
                from langfuse.langchain import CallbackHandler  # langfuse 3.x
                _lc_handler = CallbackHandler()
            except ImportError:
                from langfuse.callback import CallbackHandler  # type: ignore[no-redef]  # langfuse 2.x 回退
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


def _service_name() -> str:
    """服务名 = langgraph-{app}（bot8p 容器即 langgraph-bot8p）。
    Langfuse 无 OTel service.name，用作 trace metadata 的 service 归因。"""
    return f"langgraph-{os.getenv('APP', 'moii') or 'moii'}"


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
                from langfuse import observe as _lf_observe  # langfuse 3.x
            except ImportError:
                from langfuse.decorators import observe as _lf_observe  # type: ignore[no-redef]  # langfuse 2.x 回退
            return _lf_observe(name=name or fn.__name__, as_type=as_type)(fn)
        except Exception as e:
            logger.warning("observe 装饰失败 %s: %s", fn.__name__, e)
            return fn
    return decorator


@contextmanager
def request_span(
    name: str,
    session_id: str = "",
    paper_id: str = "",
    input: Any = None,
    **metadata: Any,
) -> Iterator[Any]:
    """
    请求级根 span:把整个 chat 请求包成一条 trace,并打上 session_id/paper_id。
    - 所有子节点(被 @observe 装饰)和 LangChain callback 都会挂到这条 trace 下
    - session_id 用于 Langfuse UI 的 Sessions tab 聚合同一 conversation 的多条 trace
    - input 会同时写到根 span 和 trace 层
    - 退出前可对 yield 的 span 对象调用 .update(output=...) / .update_trace(output=...) 补 output
    - 未启用 Langfuse 时 yield None (no-op)
    """
    if not _enabled or not _langfuse:
        yield None
        return
    try:
        # langfuse 3.x: start_as_current_span 返回上下文管理器
        span_kwargs: dict[str, Any] = {"name": name}
        if input is not None:
            span_kwargs["input"] = input
        with _langfuse.start_as_current_span(**span_kwargs) as span:
            try:
                # 只在 trace 层设置 session/user/metadata;input 已经通过
                # start_as_current_span 设置到 root observation,trace.input 会自动继承。
                # 若同时在 update_trace 传 input,Langfuse 3.x 会对 dict 做二次 json.dumps
                # 导致 UI 显示为字符串化的 JSON。
                update_kwargs: dict[str, Any] = {}
                if session_id:
                    update_kwargs["session_id"] = session_id
                if paper_id:
                    update_kwargs["paper_id"] = paper_id
                merged_metadata = {"service": _service_name(), **metadata}
                update_kwargs["metadata"] = merged_metadata
                if update_kwargs and hasattr(span, "update_trace"):
                    span.update_trace(**update_kwargs)
            except Exception as e:
                logger.debug("request_span update_trace failed: %s", e)
            yield span
    except Exception as e:
        logger.warning("request_span 创建失败,降级 no-op: %s", e)
        yield None


def set_request_output(span: Any, output: Any, **extra: Any) -> None:
    """
    给 request_span 的根 observation 补 output。trace.output 会自动从根 span 继承,
    不要额外调 update_trace(output=...),否则 Langfuse 3.x 会对 dict 做二次 json.dumps。
    span 为 None 时 no-op。
    """
    if span is None:
        return
    try:
        if hasattr(span, "update"):
            span.update(output=output, **extra)
    except Exception as e:
        logger.debug("set_request_output failed: %s", e)


async def flush() -> None:
    """关停时把缓冲发出去"""
    if _langfuse:
        try:
            _langfuse.flush()
        except Exception:
            pass
