"""FastAPI 依赖注入 — pool 等共享资源通过 Depends 取。

用法：
    # lifespan 里
    app.state.pool = await create_pool(...)

    # handler 里
    async def my_route(pool: Pool = Depends(get_pool)):
        async with pool.acquire() as conn: ...

把 pool 从模块 global 下沉到 `app.state`，好处：
- handler 不再依赖模块 global，便于单测（换 app 就换 pool）
- 启动顺序显式（pool 没 set 就会报 500，而不是 NoneType.acquire）
"""
from __future__ import annotations

import asyncpg
from fastapi import HTTPException, Request


def get_pool(request: Request) -> asyncpg.Pool:
    """从 app.state 取 pool；未初始化时返回 503。"""
    pool = getattr(request.app.state, "pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="database pool not ready")
    return pool
