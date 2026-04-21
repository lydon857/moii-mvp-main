"""商品/订单 DB 查询层 — 所有 SQL 集中这里。

Repository 约定：
- 方法只做一件事（取/存某张表的某批行），不做业务判断
- 入参是 `Connection` + 查询参数，返回值是 `dict` / `list[dict]` / 标量
- JSONB 字段通过 `_loads` 反序列化一次，不返回原始字符串
- 不 raise 业务异常，只传 DB 错误
"""
from __future__ import annotations

import json
from typing import Any

import asyncpg

from .models import (
    DDL,
    DEFAULT_SITE_ID,
    SEED_ACTIVITIES_GOODS,
    SEED_CATEGORIES,
    SEED_FEATURES,
    SEED_GOODS,
    SEED_MATERIALS,
    SEED_PACKAGE_ITEMS,
    SEED_PRICES,
    SEED_STOCK,
)


def _loads(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (dict, list)):
        return v
    return json.loads(v)


# ── Schema + seed ────────────────────────────────────────
async def ensure_schema(conn: asyncpg.Connection) -> None:
    await conn.execute(DDL)


async def seed_if_empty(conn: asyncpg.Connection) -> None:
    if await conn.fetchval("SELECT COUNT(*) FROM goods_categories"):
        return
    for c in SEED_CATEGORIES:
        await conn.execute(
            "INSERT INTO goods_categories (id, site_id, name, sort, parent_id, type_id, type, type_value) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
            c[0], DEFAULT_SITE_ID, c[1], c[2], c[3], c[4], c[5], c[6],
        )
    for g in SEED_GOODS:
        await conn.execute(
            "INSERT INTO goods_items (id, site_id, goods_name, goods_images, type_id, select_num, "
            "category_id, sale_address, is_hote, is_recomme, sale_price) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)",
            g[0], DEFAULT_SITE_ID, g[1], g[2], g[3], g[4], g[5], g[6], g[7], g[8], g[9],
        )
    for p in SEED_PRICES:
        await conn.execute(
            "INSERT INTO goods_prices (id, goods_id, specification, sale_price, activity_info) "
            "VALUES ($1,$2,$3,$4,$5)",
            p[0], p[1], p[2], p[3], json.dumps(p[4]) if p[4] else None,
        )
    for f in SEED_FEATURES:
        await conn.execute(
            "INSERT INTO goods_features (goods_id, feature_id, name, nature_list) "
            "VALUES ($1,$2,$3,$4)",
            f[0], f[1], f[2], json.dumps(f[3]),
        )
    for m in SEED_MATERIALS:
        await conn.execute(
            "INSERT INTO goods_materials (id, goods_id, name, price) VALUES ($1,$2,$3,$4)",
            m[0], m[1], m[2], m[3],
        )
    for pi in SEED_PACKAGE_ITEMS:
        await conn.execute(
            "INSERT INTO goods_package_items (package_id, goods_id, goods_name, goods_images, "
            "price_id, specification, num, sale_price) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
            pi[0], pi[1], pi[2], pi[3], pi[4], pi[5], pi[6], pi[7],
        )
    for s in SEED_STOCK:
        await conn.execute(
            "INSERT INTO goods_stock (goods_id, warehouse_id, inventory_num) VALUES ($1,$2,$3)",
            s[0], s[1], s[2],
        )
    for a in SEED_ACTIVITIES_GOODS:
        await conn.execute(
            "INSERT INTO goods_activities (goods_id, activity_text, activity_detail) VALUES ($1,$2,$3)",
            a[0], a[1], json.dumps(a[2]),
        )


# ── Goods ────────────────────────────────────────────────
async def list_categories(conn: asyncpg.Connection, site_id: str) -> list[dict]:
    rows = await conn.fetch(
        "SELECT id, name, sort, parent_id, type_id, type, type_value "
        "FROM goods_categories WHERE site_id=$1 ORDER BY sort",
        site_id,
    )
    return [dict(r) for r in rows]


async def get_goods(
    conn: asyncpg.Connection, goods_id: int, site_id: str | None = None
) -> dict | None:
    if site_id:
        row = await conn.fetchrow(
            "SELECT id, goods_name, type_id FROM goods_items WHERE id=$1 AND site_id=$2",
            goods_id, site_id,
        )
    else:
        row = await conn.fetchrow(
            "SELECT id, goods_name, sale_price, type_id, select_num, goods_images "
            "FROM goods_items WHERE id=$1",
            goods_id,
        )
    return dict(row) if row else None


async def list_stocks(conn: asyncpg.Connection, goods_id: int) -> list[dict]:
    rows = await conn.fetch(
        "SELECT warehouse_id, inventory_num FROM goods_stock WHERE goods_id=$1",
        goods_id,
    )
    return [dict(r) for r in rows]


async def list_goods(
    conn: asyncpg.Connection, site_id: str, category_id: int = 0
) -> list[dict]:
    if category_id:
        rows = await conn.fetch(
            "SELECT * FROM goods_items WHERE site_id=$1 AND category_id=$2 ORDER BY id",
            site_id, category_id,
        )
    else:
        rows = await conn.fetch(
            "SELECT * FROM goods_items WHERE site_id=$1 ORDER BY id",
            site_id,
        )
    return [dict(r) for r in rows]


async def get_category(conn: asyncpg.Connection, category_id: int) -> dict | None:
    row = await conn.fetchrow(
        "SELECT id, name FROM goods_categories WHERE id=$1", category_id
    )
    return dict(row) if row else None


async def list_prices(conn: asyncpg.Connection, goods_id: int) -> list[dict]:
    rows = await conn.fetch(
        "SELECT id, specification, sale_price, activity_info "
        "FROM goods_prices WHERE goods_id=$1 ORDER BY id",
        goods_id,
    )
    return [
        {**dict(r), "activity_info": _loads(r["activity_info"])}
        for r in rows
    ]


async def get_price(conn: asyncpg.Connection, price_id: int) -> dict | None:
    row = await conn.fetchrow(
        "SELECT specification, sale_price FROM goods_prices WHERE id=$1", price_id
    )
    return dict(row) if row else None


async def list_features(conn: asyncpg.Connection, goods_id: int) -> list[dict]:
    rows = await conn.fetch(
        "SELECT feature_id, name, nature_list FROM goods_features WHERE goods_id=$1",
        goods_id,
    )
    return [
        {"_id": r["feature_id"], "name": r["name"], "nature_list": _loads(r["nature_list"])}
        for r in rows
    ]


async def list_materials(conn: asyncpg.Connection, goods_id: int) -> list[dict]:
    rows = await conn.fetch(
        "SELECT id, name, price FROM goods_materials WHERE goods_id=$1 ORDER BY id",
        goods_id,
    )
    return [dict(r) for r in rows]


async def list_package_items(conn: asyncpg.Connection, package_id: int) -> list[dict]:
    rows = await conn.fetch(
        "SELECT goods_id, goods_name, goods_images, price_id, specification, num, sale_price "
        "FROM goods_package_items WHERE package_id=$1 ORDER BY id",
        package_id,
    )
    return [dict(r) for r in rows]


async def get_goods_activity(conn: asyncpg.Connection, goods_id: int) -> dict | None:
    row = await conn.fetchrow(
        "SELECT activity_text, activity_detail FROM goods_activities "
        "WHERE goods_id=$1 AND price_id IS NULL LIMIT 1",
        goods_id,
    )
    if not row:
        return None
    return {
        "activity_detail": _loads(row["activity_detail"]),
        "activity_text": row["activity_text"],
    }


async def get_goods_image(conn: asyncpg.Connection, goods_id: int) -> str | None:
    return await conn.fetchval(
        "SELECT goods_images FROM goods_items WHERE id=$1", goods_id
    )


# ── Orders ───────────────────────────────────────────────
async def list_orders(
    conn: asyncpg.Connection, site_id: str, limit: int = 10
) -> list[dict]:
    rows = await conn.fetch(
        "SELECT order_code, order_status, total_price, pay_time, user_name, goods, packages "
        "FROM goods_orders WHERE site_id=$1 ORDER BY created_at DESC LIMIT $2",
        site_id, limit,
    )
    return [
        {
            **dict(r),
            "goods": _loads(r["goods"]) or [],
            "packages": _loads(r["packages"]) or [],
        }
        for r in rows
    ]


async def get_order(
    conn: asyncpg.Connection, site_id: str, order_code: str
) -> dict | None:
    row = await conn.fetchrow(
        "SELECT order_code, order_status, total_price, pay_time, user_name, goods, packages "
        "FROM goods_orders WHERE site_id=$1 AND order_code=$2",
        site_id, order_code,
    )
    if not row:
        return None
    return {
        **dict(row),
        "goods": _loads(row["goods"]) or [],
        "packages": _loads(row["packages"]) or [],
    }


async def insert_order(
    conn: asyncpg.Connection,
    *,
    order_code: str,
    site_id: str,
    total_price: int,
    pay_time: str,
    user_name: str | None,
    goods: list[dict],
    packages: list[dict],
) -> None:
    await conn.execute(
        "INSERT INTO goods_orders (order_code, site_id, order_status, total_price, pay_time, "
        "user_name, goods, packages) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb)",
        order_code, site_id, 1, total_price, pay_time, user_name,
        json.dumps(goods, ensure_ascii=False),
        json.dumps(packages, ensure_ascii=False),
    )
