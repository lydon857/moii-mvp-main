"""
商品/订单 Mock API — 对齐《商品 API.md》七接口
路径与字段严格按文档；切 BASE URL 即可换到真实上游。
金额单位：分。
"""

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime

import asyncpg
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from typing import Any

from core.request_id import install_tracing

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [rid=%(rid)s] %(name)s %(levelname)s %(message)s",
)
logger = logging.getLogger("mock-menu")

# ── 数据库配置 ──────────────────────────────────────────
DB_HOST = os.getenv("DB_HOST", "db_postgres")
DB_PORT = int(os.getenv("DB_PORT", 5432))
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "dify")

DEFAULT_SITE_ID = "5009992233"

pool: asyncpg.Pool | None = None


# ── DDL ─────────────────────────────────────────────────
DDL = """
CREATE TABLE IF NOT EXISTS goods_categories (
    id              INTEGER PRIMARY KEY,
    site_id         VARCHAR(32) NOT NULL,
    name            VARCHAR(64),
    sort            INTEGER DEFAULT 0,
    parent_id       INTEGER DEFAULT 0,
    type_id         INTEGER DEFAULT 1,
    type            INTEGER DEFAULT 1,
    type_value      INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS goods_items (
    id              INTEGER PRIMARY KEY,
    site_id         VARCHAR(32) NOT NULL,
    goods_name      VARCHAR(128) NOT NULL,
    goods_images    TEXT,
    type_id         INTEGER DEFAULT 1,
    select_num      INTEGER DEFAULT 0,
    category_id     INTEGER,
    sale_address    VARCHAR(64),
    is_hote         INTEGER DEFAULT 0,
    is_recomme      INTEGER DEFAULT 0,
    sale_price      INTEGER
);

CREATE TABLE IF NOT EXISTS goods_prices (
    id              INTEGER PRIMARY KEY,
    goods_id        INTEGER NOT NULL,
    specification   VARCHAR(32),
    sale_price      INTEGER,
    activity_info   JSONB
);

CREATE TABLE IF NOT EXISTS goods_features (
    id              SERIAL PRIMARY KEY,
    goods_id        INTEGER NOT NULL,
    feature_id      INTEGER NOT NULL,
    name            VARCHAR(64),
    nature_list     JSONB
);

CREATE TABLE IF NOT EXISTS goods_materials (
    id              INTEGER PRIMARY KEY,
    goods_id        INTEGER NOT NULL,
    name            VARCHAR(64),
    price           INTEGER
);

CREATE TABLE IF NOT EXISTS goods_package_items (
    id              SERIAL PRIMARY KEY,
    package_id      INTEGER NOT NULL,
    goods_id        INTEGER NOT NULL,
    goods_name      VARCHAR(128),
    goods_images    TEXT,
    price_id        INTEGER,
    specification   VARCHAR(32),
    num             INTEGER DEFAULT 1,
    sale_price      INTEGER
);

CREATE TABLE IF NOT EXISTS goods_stock (
    goods_id        INTEGER NOT NULL,
    warehouse_id    INTEGER NOT NULL DEFAULT 1,
    inventory_num   INTEGER DEFAULT 0,
    PRIMARY KEY (goods_id, warehouse_id)
);

CREATE TABLE IF NOT EXISTS goods_activities (
    id              SERIAL PRIMARY KEY,
    goods_id        INTEGER,
    price_id        INTEGER,
    activity_text   VARCHAR(128),
    activity_detail JSONB
);

CREATE TABLE IF NOT EXISTS goods_orders (
    order_code      VARCHAR(64) PRIMARY KEY,
    site_id         VARCHAR(32) NOT NULL,
    order_status    INTEGER DEFAULT 1,
    total_price     INTEGER DEFAULT 0,
    pay_time        VARCHAR(32),
    user_name       VARCHAR(64),
    goods           JSONB,
    packages        JSONB,
    created_at      TIMESTAMP DEFAULT NOW()
);
"""


# ── seed 数据：来自《商品 API.md》示例 ──────────────────
SEED_CATEGORIES = [
    (584, "商品套餐", 2, 0, 1, 2, 5),
    (278, "推荐", 3, 0, 1, 2, -1),
    (279, "限时促销", 4, 0, 1, 2, 1),
    (280, "买N件打折", 5, 0, 1, 2, 2),
    (281, "第N件打折", 6, 0, 1, 2, 3),
    (282, "满额立减", 7, 0, 1, 2, 4),
    (284, "饮料", 8, 0, 1, 1, 6),
    (285, "零食", 9, 0, 1, 1, 6),
    (286, "饮品", 10, 0, 3, 1, 6),
    (287, "面包", 11, 0, 3, 1, 6),
]

# id, goods_name, images, type_id, select_num, category_id, sale_address, is_hote, is_recomme, sale_price
SEED_GOODS = [
    (823, "桂花龙井茶",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/茶小开桂花龙井茶饮料_500ml.png",
     1, 0, 284, "1,2,3,5", 0, 1, 555),
    (46, "全选套餐",
     "http://yedone.oss-cn-hangzhou.aliyuncs.com/uploads/5009992233/20251211/693a717193a4b.jpg",
     5, 2, None, "0", 0, 0, 399),
    (933, "伊利安慕希原味酸奶",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/伊利安慕希原味酸奶_205g.png",
     1, 0, 284, "2,3", 0, 0, 700),
    (824, "果缤纷阳光橙",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/果缤纷阳光橙_450mL.jpg",
     1, 0, 284, "1,2,3", 0, 0, 200),
    (827, "顽皮兔每日果蔬胡萝卜果汁果冻",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/顽皮兔每日果蔬胡萝卜果汁果冻_270g.jpg",
     1, 0, 285, "1,2,3", 0, 0, 12000),
    (829, "自制奶茶",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/uploads/5009992233/20251210/69395879b5fc6.blob",
     3, 0, 286, "1,2,3", 0, 1, 500),
    (995, "自制可乐",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/uploads/5009992233/20251218/694407e5209d6.blob",
     1, 0, 284, "1,2,3", 0, 0, 100),
]

# id, goods_id, spec, price, activity_info(json or None)
SEED_PRICES = [
    (458, 829, "小", 1000, {"activity_detail": [{"activity_text": "第2件打10折", "num": 2, "ratio": 10, "total_price": None, "sub_price": None, "promotion_price": None}], "activity_text": "第2件打10折"}),
    (459, 829, "大", 4000, {"activity_detail": [{"activity_text": "第2件打2折", "num": 2, "ratio": 2, "total_price": None, "sub_price": None, "promotion_price": None}], "activity_text": "第2件打2折"}),
    (485, 829, "大大", 3000, {"activity_detail": [{"activity_text": "第2件打3折", "num": 2, "ratio": 3, "total_price": None, "sub_price": None, "promotion_price": None}], "activity_text": "第2件打3折"}),
    (486, 829, "小小", 500, {"activity_detail": [{"activity_text": "第2件打4折", "num": 2, "ratio": 4, "total_price": None, "sub_price": None, "promotion_price": None}], "activity_text": "第2件打4折"}),
    (505, 995, "大", 100, None),
    (506, 995, "中", 100, None),
]

SEED_FEATURES = [
    # goods_id, feature_id, name, nature_list
    (823, 105, "温度", [{"_id": 105, "nature": "冰"}, {"_id": 105, "nature": "常温"}, {"_id": 105, "nature": "100°"}, {"_id": 105, "nature": "-100°"}]),
    (824, 105, "温度", [{"_id": 105, "nature": "冰"}, {"_id": 105, "nature": "常温"}, {"_id": 105, "nature": "100°"}, {"_id": 105, "nature": "-100°"}]),
    (829, 124, "温度", [{"_id": 124, "nature": "10°"}, {"_id": 124, "nature": "20°"}, {"_id": 124, "nature": "30°"}]),
]

SEED_MATERIALS = [
    (214, 829, "布丁", 200),
    (216, 829, "布丁", 200),
    (241, 829, "布丁", 1),
    (282, 829, "布丁", 200),
    (283, 829, "布丁", 200),
    (293, 829, "布丁", 200),
    (294, 829, "布丁", 200),
]

# package_id, goods_id, name, images, price_id, spec, num, sale_price
SEED_PACKAGE_ITEMS = [
    (46, 827, "顽皮兔每日果蔬胡萝卜果汁果冻",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/goods/20251107/顽皮兔每日果蔬胡萝卜果汁果冻_270g.jpg",
     None, None, 2, 1000),
    (46, 995, "自制可乐",
     "https://yedone.oss-cn-hangzhou.aliyuncs.com/uploads/5009992233/20251218/694407e5209d6.blob",
     506, "中", 3, 100),
]

# goods_id, warehouse_id, inventory_num
SEED_STOCK = [
    (823, 1, 68),
    (824, 1, 100),
    (827, 1, 50),
    (829, 1, 30),
    (933, 1, 80),
    (995, 1, 120),
    (46, 1, 20),
]

# goods_id, activity_text, activity_detail(json)
SEED_ACTIVITIES_GOODS = [
    (823, "买2件打9折", [
        {"activity_text": "买2件打9折", "num": 2, "ratio": 9, "total_price": None, "sub_price": None, "promotion_price": None},
        {"activity_text": "买3件打8折", "num": 3, "ratio": 8, "total_price": None, "sub_price": None, "promotion_price": None},
        {"activity_text": "买4件打7折", "num": 4, "ratio": 7, "total_price": None, "sub_price": None, "promotion_price": None},
    ]),
    (824, "满10减1.1", [
        {"activity_text": "满10减1.1", "num": None, "ratio": None, "total_price": 1000, "sub_price": 110, "promotion_price": None},
        {"activity_text": "满20减2", "num": None, "ratio": None, "total_price": 2000, "sub_price": 200, "promotion_price": None},
        {"activity_text": "满30减5", "num": None, "ratio": None, "total_price": 3000, "sub_price": 500, "promotion_price": None},
    ]),
    (827, "限时促销", [
        {"activity_text": "限时促销", "num": None, "ratio": None, "total_price": None, "sub_price": None, "promotion_price": 12000},
    ]),
]


# ── 启动 ────────────────────────────────────────────────
async def _ensure_database() -> None:
    try:
        sys_conn = await asyncpg.connect(
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD, database="postgres",
        )
    except Exception:
        return
    try:
        exists = await sys_conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", DB_NAME
        )
        if not exists:
            await sys_conn.execute(f'CREATE DATABASE "{DB_NAME}"')
    finally:
        await sys_conn.close()


async def _seed(conn: asyncpg.Connection) -> None:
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool
    await _ensure_database()
    pool = await asyncpg.create_pool(
        host=DB_HOST, port=DB_PORT,
        user=DB_USER, password=DB_PASSWORD,
        database=DB_NAME,
        min_size=2, max_size=10,
    )
    async with pool.acquire() as conn:
        await conn.execute(DDL)
        await _seed(conn)
    yield
    await pool.close()


app = FastAPI(title="商品/订单 Mock API", lifespan=lifespan)
install_tracing(app)


def ok(data: Any) -> dict:
    return {"code": 200, "msg": "success", "data": data}


def err(code: int, msg: str) -> dict:
    return {"code": code, "msg": msg, "data": None}


def _loads(v):
    if v is None:
        return None
    if isinstance(v, (dict, list)):
        return v
    return json.loads(v)


# ── 1. 获取分类 ────────────────────────────────────────
@app.get("/api/goods/categories")
async def goods_categories(site_id: str = Query(...)):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, name, sort, parent_id, type_id, type, type_value "
            "FROM goods_categories WHERE site_id=$1 ORDER BY sort",
            site_id,
        )
    return ok([dict(r) for r in rows])


# ── 2. 获取库存 ────────────────────────────────────────
@app.get("/api/goods/stock")
async def goods_stock(
    site_id: str = Query(...),
    goods_id: int = Query(...),
    type_id: int = 1,
    warehouse_id: int = 1,
):
    async with pool.acquire() as conn:
        goods = await conn.fetchrow(
            "SELECT id, goods_name, type_id FROM goods_items WHERE id=$1 AND site_id=$2",
            goods_id, site_id,
        )
        if not goods:
            return err(404, f"商品 {goods_id} 不存在")
        stocks = await conn.fetch(
            "SELECT warehouse_id, inventory_num FROM goods_stock WHERE goods_id=$1",
            goods_id,
        )
    total = sum(s["inventory_num"] for s in stocks)
    return ok({
        "goods_id": goods["id"],
        "goods_name": goods["goods_name"],
        "type_id": goods["type_id"],
        "total_inventory_num": total,
        "warehouse_stocks": [
            {"warehouse_id": s["warehouse_id"], "inventory_num": s["inventory_num"]}
            for s in stocks
        ],
    })


# ── 3. 获取商品列表 ────────────────────────────────────
async def _build_goods_item(conn, g) -> dict:
    goods_id = g["id"]
    cat = None
    if g["category_id"]:
        cat_row = await conn.fetchrow(
            "SELECT id, name FROM goods_categories WHERE id=$1", g["category_id"]
        )
        if cat_row:
            cat = {"id": cat_row["id"], "name": cat_row["name"]}

    prices = await conn.fetch(
        "SELECT id, specification, sale_price, activity_info FROM goods_prices WHERE goods_id=$1 ORDER BY id",
        goods_id,
    )
    price_info = [
        {
            "id": p["id"],
            "specification": p["specification"],
            "sale_price": p["sale_price"],
            "activity_info": _loads(p["activity_info"]),
        }
        for p in prices
    ]

    feats = await conn.fetch(
        "SELECT feature_id, name, nature_list FROM goods_features WHERE goods_id=$1",
        goods_id,
    )
    feature_info = [
        {"_id": f["feature_id"], "name": f["name"], "nature_list": _loads(f["nature_list"])}
        for f in feats
    ]

    mats = await conn.fetch(
        "SELECT id, name, price FROM goods_materials WHERE goods_id=$1 ORDER BY id",
        goods_id,
    )
    material_infos = [dict(m) for m in mats]

    pkg_rows = await conn.fetch(
        "SELECT goods_id, goods_name, goods_images, price_id, specification, num, sale_price "
        "FROM goods_package_items WHERE package_id=$1 ORDER BY id",
        goods_id,
    )
    goods_infos = [dict(r) for r in pkg_rows]

    act = await conn.fetchrow(
        "SELECT activity_text, activity_detail FROM goods_activities "
        "WHERE goods_id=$1 AND price_id IS NULL LIMIT 1",
        goods_id,
    )
    activity_info = None
    if act:
        activity_info = {
            "activity_detail": _loads(act["activity_detail"]),
            "activity_text": act["activity_text"],
        }

    return {
        "id": g["id"],
        "goods_name": g["goods_name"],
        "goods_images": g["goods_images"],
        "type_id": g["type_id"],
        "select_num": g["select_num"],
        "category_info": cat,
        "sale_address": g["sale_address"],
        "is_hote": g["is_hote"],
        "is_recomme": g["is_recomme"],
        "sale_price": g["sale_price"],
        "price_info": price_info,
        "feature_info": feature_info,
        "material_infos": material_infos,
        "goods_infos": goods_infos,
        "activity_info": activity_info,
    }


@app.get("/api/goods/list")
async def goods_list(
    site_id: str = Query(...),
    category_id: int = 0,
    area_id: str | None = None,
    level_id: str | None = None,
):
    async with pool.acquire() as conn:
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
        return ok([await _build_goods_item(conn, g) for g in rows])


# ── 4. 计算价格 ────────────────────────────────────────
class CalcGoodsFeature(BaseModel):
    id: int | None = None
    nature: str | None = None


class CalcGoodsMaterial(BaseModel):
    id: int | None = None
    material_id: int | None = None
    material_name: str | None = None
    num: int = 1


class CalcGoods(BaseModel):
    id: int | None = None
    goods_id: int | None = None  # 兼容文档示例
    goods_name: str | None = None
    price_id: int | None = None
    num: int = 1
    features: list[CalcGoodsFeature] = Field(default_factory=list)
    goods_materials: list[CalcGoodsMaterial] = Field(default_factory=list)


class CalcPackageGoods(BaseModel):
    id: int | None = None
    goods_id: int | None = None
    price_id: int | None = None
    num: int | None = 1
    goods_name: str | None = None
    features: list[CalcGoodsFeature] = Field(default_factory=list)


class CalcPackage(BaseModel):
    id: int | None = None
    goods_name: str | None = None
    num: int = 1
    goods: list[CalcPackageGoods] = Field(default_factory=list)

    # 文档示例里用的 _id，这里兼容
    class Config:
        extra = "allow"


class CalcRequest(BaseModel):
    site_id: str
    client_id: str | None = None
    area_id: str | None = None
    user_card_md5: str | None = None
    shift_id: str | None = None
    user_level: str | None = None
    level_id: Any = None
    from_type: int | None = None
    order_type: int | None = None
    sale_address: int | None = None
    goods: list[CalcGoods] = Field(default_factory=list)
    packages: list[CalcPackage] = Field(default_factory=list)
    user_id: int | None = None
    user_name: str | None = None
    operator_name: str | None = None

    class Config:
        extra = "allow"


async def _calc_goods_detail(conn, g: CalcGoods) -> dict:
    """简单试算：单价×数量，不算活动/小料折扣（mock 仅保形状）"""
    gid = g.goods_id or g.id
    goods = await conn.fetchrow(
        "SELECT id, goods_name, sale_price FROM goods_items WHERE id=$1", gid
    )
    if not goods:
        raise HTTPException(status_code=400, detail=f"商品不存在: goods_id={gid}")
    unit_price = goods["sale_price"] or 0
    if g.price_id:
        spec = await conn.fetchrow(
            "SELECT sale_price FROM goods_prices WHERE id=$1", g.price_id
        )
        if spec and spec["sale_price"] is not None:
            unit_price = spec["sale_price"]

    goods_amount = unit_price * g.num
    return {
        "goods_id": gid,
        "goods_name": goods["goods_name"] if goods else (g.goods_name or ""),
        "num": g.num,
        "price_id": g.price_id,
        "original_sale_price": unit_price,
        "sale_price": unit_price,
        "goods_amount": goods_amount,
        "material_amount": 0,
        "activity_discount": 0,
        "subtotal": goods_amount,
        "goods_materials": [],
        "activity_info": None,
    }


async def _calc_package_detail(conn, p: CalcPackage) -> dict:
    extras = p.model_dump() if hasattr(p, "model_dump") else p.dict()
    pid = p.id or extras.get("_id")
    pkg = await conn.fetchrow(
        "SELECT id, goods_name, type_id, select_num, sale_price FROM goods_items WHERE id=$1",
        pid,
    )
    unit_price = (pkg["sale_price"] if pkg else 0) or 0
    package_amount = unit_price * p.num

    goods_infos = []
    for ig in p.goods:
        gid = ig.goods_id or ig.id
        row = await conn.fetchrow("SELECT goods_name FROM goods_items WHERE id=$1", gid)
        spec_name = None
        inner_price = 0
        if ig.price_id:
            spec = await conn.fetchrow(
                "SELECT specification, sale_price FROM goods_prices WHERE id=$1", ig.price_id
            )
            if spec:
                spec_name = spec["specification"]
                inner_price = spec["sale_price"] or 0
        goods_infos.append({
            "goods_id": gid,
            "goods_name": row["goods_name"] if row else ig.goods_name,
            "price_id": ig.price_id,
            "specification": spec_name,
            "num": ig.num or 1,
            "sale_price": inner_price,
            "features": [f.model_dump() if hasattr(f, "model_dump") else f.dict() for f in ig.features],
        })

    return {
        "package_id": pid,
        "package_name": pkg["goods_name"] if pkg else (p.goods_name or ""),
        "type_id": pkg["type_id"] if pkg else 0,
        "select_num": pkg["select_num"] if pkg else 0,
        "num": p.num,
        "original_sale_price": unit_price,
        "sale_price": unit_price,
        "package_amount": package_amount,
        "activity_discount": 0,
        "subtotal": package_amount,
        "goods_infos": goods_infos,
    }


async def _calc(req: CalcRequest) -> dict:
    async with pool.acquire() as conn:
        goods_details = [await _calc_goods_detail(conn, g) for g in req.goods]
        pkg_details = [await _calc_package_detail(conn, p) for p in req.packages]

    total_price = sum(d["subtotal"] for d in goods_details) \
        + sum(d["subtotal"] for d in pkg_details)

    return {
        "goods_details": goods_details,
        "packages": pkg_details,
        "original_total_price": total_price,
        "total_discount": 0,
        "total_price": total_price,
    }


@app.post("/api/order/calc-price")
async def calc_price(req: CalcRequest):
    return ok(await _calc(req))


# ── 5. 订单列表 ────────────────────────────────────────
@app.get("/api/order/list")
async def order_list(site_id: str = Query(...), limit: int = 10):
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT order_code, order_status, total_price, pay_time, user_name, goods, packages "
            "FROM goods_orders WHERE site_id=$1 ORDER BY created_at DESC LIMIT $2",
            site_id, limit,
        )
    return ok([
        {
            "order_code": r["order_code"],
            "order_status": r["order_status"],
            "total_price": r["total_price"],
            "pay_time": r["pay_time"],
            "user_name": r["user_name"],
            "goods": _loads(r["goods"]) or [],
            "packages": _loads(r["packages"]) or [],
        }
        for r in rows
    ])


# ── 6. 订单详情 ────────────────────────────────────────
@app.get("/api/order/detail")
async def order_detail(site_id: str = Query(...), order_code: str = Query(...)):
    async with pool.acquire() as conn:
        r = await conn.fetchrow(
            "SELECT order_code, order_status, total_price, pay_time, user_name, goods, packages "
            "FROM goods_orders WHERE site_id=$1 AND order_code=$2",
            site_id, order_code,
        )
    if not r:
        return err(404, f"订单 {order_code} 不存在")
    return ok({
        "order_code": r["order_code"],
        "order_status": r["order_status"],
        "total_price": r["total_price"],
        "pay_time": r["pay_time"],
        "user_name": r["user_name"],
        "goods": _loads(r["goods"]) or [],
        "packages": _loads(r["packages"]) or [],
    })


# ── 7. 创建订单 ────────────────────────────────────────
@app.get("/health")
async def health():
    status = "ok"
    if pool:
        try:
            async with pool.acquire() as conn:
                await conn.fetchval("SELECT 1")
        except Exception:
            status = "db_error"
    else:
        status = "no_pool"
    return {"status": status, "service": "menu"}


@app.post("/api/order/create")
async def order_create(req: CalcRequest):
    calc = await _calc(req)
    order_code = f"SP{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    pay_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    async with pool.acquire() as conn:
        # 查 goods_images，按文档 order/detail 的 goods 字段格式存储
        order_goods = []
        for d in calc["goods_details"]:
            row = await conn.fetchrow(
                "SELECT goods_images FROM goods_items WHERE id=$1", d["goods_id"]
            )
            order_goods.append({
                "goods_id": d["goods_id"],
                "goods_name": d["goods_name"],
                "goods_images": row["goods_images"] if row else None,
                "price_id": d["price_id"],
                "num": d["num"],
                "sale_price": d["sale_price"],
                "total_price": d["subtotal"],
            })

        # 按文档 order/detail 的 packages.goods 字段格式存储
        order_packages = []
        for d in calc["packages"]:
            pkg_goods = []
            for ig in d["goods_infos"]:
                row = await conn.fetchrow(
                    "SELECT goods_images FROM goods_items WHERE id=$1", ig["goods_id"]
                )
                pkg_goods.append({
                    "goods_id": ig["goods_id"],
                    "goods_name": ig["goods_name"],
                    "goods_images": row["goods_images"] if row else None,
                    "price_id": ig["price_id"],
                    "num": ig["num"],
                    "sale_price": ig["sale_price"],
                    "total_price": ig["sale_price"] * (ig["num"] or 1),
                })
            order_packages.append({
                "package_id": str(d["package_id"]) if d["package_id"] is not None else None,
                "package_name": d["package_name"],
                "num": d["num"],
                "total_price": d["subtotal"],
                "goods": pkg_goods,
            })

        await conn.execute(
            "INSERT INTO goods_orders (order_code, site_id, order_status, total_price, pay_time, "
            "user_name, goods, packages) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb)",
            order_code, req.site_id, 1, calc["total_price"], pay_time, req.user_name,
            json.dumps(order_goods, ensure_ascii=False),
            json.dumps(order_packages, ensure_ascii=False),
        )

    return ok({"order_id": order_code, "order_code": order_code})


