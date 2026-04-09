"""
全链路 request_id 追踪 — 方案 C(轻量版)

- ContextVar 存储当前请求的 rid
- FastAPI middleware:入口若 header 无 X-Request-ID 则生成,响应回写
- LogFilter:把 rid 注入 LogRecord,日志格式 [rid=xxx]
- httpx event hook:出站调用自动透传 X-Request-ID

用法:
  from request_id import install_tracing
  install_tracing(app, httpx_client_factory=...)
"""

from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar

from fastapi import FastAPI, Request

REQUEST_ID_HEADER = "X-Request-ID"
_current_rid: ContextVar[str] = ContextVar("rid", default="-")

# 模块 import 时立即给 LogRecord 加默认 rid 字段,
# 避免 basicConfig format 含 %(rid)s 时,early import 阶段崩溃
_old_factory = logging.getLogRecordFactory()


def _record_factory(*args, **kwargs):
    record = _old_factory(*args, **kwargs)
    if not hasattr(record, "rid"):
        try:
            record.rid = _current_rid.get()
        except Exception:
            record.rid = "-"
    return record


logging.setLogRecordFactory(_record_factory)


def get_rid() -> str:
    return _current_rid.get()


def set_rid(rid: str) -> None:
    _current_rid.set(rid)


class RequestIdLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.rid = _current_rid.get()
        return True


async def _httpx_inject_rid(request) -> None:
    """httpx event hook:出站请求自动带上当前 rid"""
    rid = _current_rid.get()
    if rid and rid != "-":
        request.headers.setdefault(REQUEST_ID_HEADER, rid)


def install_tracing(app: FastAPI) -> None:
    """对 FastAPI 应用安装 request_id middleware + 日志 filter。
    httpx 客户端需要单独在创建处加 event_hooks={'request': [_httpx_inject_rid]}。
    """
    # 1. 日志 filter — 加到 root,所有 logger 自动继承
    rid_filter = RequestIdLogFilter()
    root = logging.getLogger()
    if not any(isinstance(f, RequestIdLogFilter) for f in root.filters):
        root.addFilter(rid_filter)
        for h in root.handlers:
            h.addFilter(rid_filter)

    # 2. FastAPI middleware
    @app.middleware("http")
    async def _request_id_middleware(request: Request, call_next):
        rid = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex[:16]
        token = _current_rid.set(rid)
        try:
            response = await call_next(request)
            response.headers[REQUEST_ID_HEADER] = rid
            return response
        finally:
            _current_rid.reset(token)
