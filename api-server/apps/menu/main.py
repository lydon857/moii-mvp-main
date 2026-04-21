"""
商品/订单 Mock API — 对齐《商品 API.md》七接口
路径与字段严格按文档；切 BASE URL 即可换到真实上游。
金额单位：分。

布局：
- main.py       — app + routes + lifespan（你在看）
- schemas.py    — pydantic 请求模型
- models.py     — DDL + seed 数据
- repository.py — 所有 DB 查询
- services.py   — 试算/建单业务逻辑
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import asyncpg
from fastapi import Depends, FastAPI, Query

from core.app_factory import create_app
from core.db import create_pool, ensure_database
from core.dependencies import get_pool
from core.health import add_health_endpoint

from . import repository as repo
from . import services
from .schemas import CalcRequest

logger = logging.getLogger("mock-menu")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ensure_database()
    app.state.pool = await create_pool()
    async with app.state.pool.acquire() as conn:
        await repo.ensure_schema(conn)
        await repo.seed_if_empty(conn)
    yield
    await app.state.pool.close()


app = create_app(title="商品/订单 Mock API", lifespan=lifespan)
add_health_endpoint(app, service="menu", has_db=True)


def ok(data) -> dict:
    return {"code": 200, "msg": "success", "data": data}


def err(code: int, msg: str) -> dict:
    return {"code": code, "msg": msg, "data": None}


# ── 1. 获取分类 ────────────────────────────────────────
@app.get("/api/goods/categories")
async def goods_categories(
    site_id: str = Query(...),
    pool: asyncpg.Pool = Depends(get_pool),
):
    async with pool.acquire() as conn:
        return ok(await repo.list_categories(conn, site_id))


# ── 2. 获取库存 ────────────────────────────────────────
@app.get("/api/goods/stock")
async def goods_stock(
    site_id: str = Query(...),
    goods_id: int = Query(...),
    type_id: int = 1,
    warehouse_id: int = 1,
    pool: asyncpg.Pool = Depends(get_pool),
):
    async with pool.acquire() as conn:
        goods = await repo.get_goods(conn, goods_id, site_id=site_id)
        if not goods:
            return err(404, f"商品 {goods_id} 不存在")
        stocks = await repo.list_stocks(conn, goods_id)

    return ok({
        "goods_id": goods["id"],
        "goods_name": goods["goods_name"],
        "type_id": goods["type_id"],
        "total_inventory_num": sum(s["inventory_num"] for s in stocks),
        "warehouse_stocks": stocks,
    })


# ── 3. 获取商品列表 ────────────────────────────────────
@app.get("/api/goods/list")
async def goods_list(
    site_id: str = Query(...),
    category_id: int = 0,
    area_id: str | None = None,
    level_id: str | None = None,
    pool: asyncpg.Pool = Depends(get_pool),
):
    async with pool.acquire() as conn:
        rows = await repo.list_goods(conn, site_id, category_id)
        return ok([await services.build_goods_item(conn, g) for g in rows])


# ── 4. 计算价格 ────────────────────────────────────────
@app.post("/api/order/calc-price")
async def calc_price(
    req: CalcRequest,
    pool: asyncpg.Pool = Depends(get_pool),
):
    async with pool.acquire() as conn:
        return ok(await services.calc_order(conn, req))


# ── 5. 订单列表 ────────────────────────────────────────
@app.get("/api/order/list")
async def order_list(
    site_id: str = Query(...),
    limit: int = 10,
    pool: asyncpg.Pool = Depends(get_pool),
):
    async with pool.acquire() as conn:
        return ok(await repo.list_orders(conn, site_id, limit))


# ── 6. 订单详情 ────────────────────────────────────────
@app.get("/api/order/detail")
async def order_detail(
    site_id: str = Query(...),
    order_code: str = Query(...),
    pool: asyncpg.Pool = Depends(get_pool),
):
    async with pool.acquire() as conn:
        order = await repo.get_order(conn, site_id, order_code)
    if not order:
        return err(404, f"订单 {order_code} 不存在")
    return ok(order)


# ── 7. 创建订单 ────────────────────────────────────────
@app.post("/api/order/create")
async def order_create(
    req: CalcRequest,
    pool: asyncpg.Pool = Depends(get_pool),
):
    async with pool.acquire() as conn:
        return ok(await services.create_order(conn, req))
