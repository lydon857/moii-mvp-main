"""共享 FastAPI 应用工厂"""
from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.log import setup_logging
from core.request_id import install_tracing


def create_app(
    *,
    title: str,
    description: str = "",
    version: str = "v1.0.0",
    lifespan: Any = None,
    cors: bool = False,
) -> FastAPI:
    """创建标准化的 FastAPI 应用：日志 + request-id 追踪 + 可选 CORS。"""
    setup_logging()

    app = FastAPI(
        title=title,
        description=description,
        version=version,
        lifespan=lifespan,
    )
    install_tracing(app)

    if cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=os.getenv(
                "CORS_ORIGINS", "http://localhost:3001,http://localhost"
            ).split(","),
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    return app
