"""共享健康检查端点构建器"""
from __future__ import annotations

import asyncpg
import httpx

from fastapi import FastAPI

from core.http import get_client


def add_health_endpoint(
    app: FastAPI,
    *,
    service: str,
    get_pool=None,
    upstream_url: str = "",
    upstream_path: str = "",
    db_name: str | None = None,
) -> None:
    """为 app 注册 /health 端点。

    Args:
        service: 服务名称（如 "billing-adapter"）
        get_pool: 返回 asyncpg.Pool 的 callable（DB 类服务）
        upstream_url: 上游 HTTP 服务地址（proxy 类服务）
        upstream_path: 上游健康探测路径
        db_name: 显示用的数据库名
    """

    @app.get("/health", operation_id="health")
    async def health():
        from core.version import get_version
        result = {"status": "ok", "service": service, "version": get_version()}

        if get_pool is not None:
            pool = get_pool()
            if pool is None:
                result["status"] = "degraded"
                result["database"] = "no_pool"
            else:
                try:
                    async with pool.acquire() as conn:
                        await conn.fetchval("SELECT 1")
                    result["database"] = "connected"
                    if db_name:
                        result["db_name"] = db_name
                except Exception:
                    result["status"] = "degraded"
                    result["database"] = "disconnected"

        if upstream_url and upstream_path:
            try:
                client = await get_client()
                resp = await client.post(
                    f"{upstream_url}{upstream_path}",
                    json={"paper_id": "health_check"},
                )
                result["upstream"] = (
                    "connected" if resp.status_code in (200, 400)
                    else f"HTTP {resp.status_code}"
                )
            except Exception:
                result["status"] = "degraded"
                result["upstream"] = "unreachable"

        return result
