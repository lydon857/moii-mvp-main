"""轻量 request_id 追踪 — 模块 import 时即注入 LogRecord 默认 rid"""
from __future__ import annotations
import logging
import uuid
from contextvars import ContextVar
from fastapi import FastAPI, Request

REQUEST_ID_HEADER = "X-Request-ID"
_current_rid: ContextVar[str] = ContextVar("rid", default="-")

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


async def httpx_inject_rid(request) -> None:
    rid = _current_rid.get()
    if rid and rid != "-":
        request.headers.setdefault(REQUEST_ID_HEADER, rid)


def install_tracing(app: FastAPI) -> None:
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
