"""menu 业务逻辑 — 组装商品详情 / 计算订单金额 / 构建订单持久化视图"""
from __future__ import annotations

from datetime import datetime

import asyncpg
from fastapi import HTTPException

from . import repository as repo
from .schemas import CalcGoods, CalcPackage, CalcRequest


async def build_goods_item(conn: asyncpg.Connection, g: dict) -> dict:
    """把 goods_items 行拼装成含分类/价格/特性/小料/包含商品/活动的完整商品 DTO。"""
    goods_id = g["id"]
    category_info = None
    if g["category_id"]:
        cat = await repo.get_category(conn, g["category_id"])
        if cat:
            category_info = {"id": cat["id"], "name": cat["name"]}

    return {
        "id": g["id"],
        "goods_name": g["goods_name"],
        "goods_images": g["goods_images"],
        "type_id": g["type_id"],
        "select_num": g["select_num"],
        "category_info": category_info,
        "sale_address": g["sale_address"],
        "is_hote": g["is_hote"],
        "is_recomme": g["is_recomme"],
        "sale_price": g["sale_price"],
        "price_info": await repo.list_prices(conn, goods_id),
        "feature_info": await repo.list_features(conn, goods_id),
        "material_infos": await repo.list_materials(conn, goods_id),
        "goods_infos": await repo.list_package_items(conn, goods_id),
        "activity_info": await repo.get_goods_activity(conn, goods_id),
    }


async def _calc_goods_detail(conn: asyncpg.Connection, g: CalcGoods) -> dict:
    """单商品试算：单价×数量，不算活动/小料折扣（mock 仅保形状）。"""
    gid = g.goods_id or g.id
    goods = await repo.get_goods(conn, gid)
    if not goods:
        raise HTTPException(status_code=400, detail=f"商品不存在: goods_id={gid}")
    unit_price = goods["sale_price"] or 0
    if g.price_id:
        spec = await repo.get_price(conn, g.price_id)
        if spec and spec["sale_price"] is not None:
            unit_price = spec["sale_price"]

    goods_amount = unit_price * g.num
    return {
        "goods_id": gid,
        "goods_name": goods["goods_name"],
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


async def _calc_package_detail(conn: asyncpg.Connection, p: CalcPackage) -> dict:
    """套餐试算：把套餐里每个内部商品的规格/单价填齐。"""
    extras = p.model_dump() if hasattr(p, "model_dump") else p.dict()
    pid = p.id or extras.get("_id")
    pkg = await repo.get_goods(conn, pid) if pid else None
    unit_price = (pkg["sale_price"] if pkg else 0) or 0
    package_amount = unit_price * p.num

    goods_infos = []
    for ig in p.goods:
        gid = ig.goods_id or ig.id
        inner = await repo.get_goods(conn, gid) if gid else None
        spec_name = None
        inner_price = 0
        if ig.price_id:
            spec = await repo.get_price(conn, ig.price_id)
            if spec:
                spec_name = spec["specification"]
                inner_price = spec["sale_price"] or 0
        goods_infos.append({
            "goods_id": gid,
            "goods_name": inner["goods_name"] if inner else ig.goods_name,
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


async def calc_order(conn: asyncpg.Connection, req: CalcRequest) -> dict:
    """订单试算：goods + packages，汇总 total。"""
    goods_details = [await _calc_goods_detail(conn, g) for g in req.goods]
    pkg_details = [await _calc_package_detail(conn, p) for p in req.packages]

    total_price = (
        sum(d["subtotal"] for d in goods_details)
        + sum(d["subtotal"] for d in pkg_details)
    )

    return {
        "goods_details": goods_details,
        "packages": pkg_details,
        "original_total_price": total_price,
        "total_discount": 0,
        "total_price": total_price,
    }


async def create_order(conn: asyncpg.Connection, req: CalcRequest) -> dict:
    """创建订单：算价 → 拼持久化视图 → 落库，返回 order_code。"""
    calc = await calc_order(conn, req)
    order_code = f"SP{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
    pay_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    order_goods = []
    for d in calc["goods_details"]:
        image = await repo.get_goods_image(conn, d["goods_id"])
        order_goods.append({
            "goods_id": d["goods_id"],
            "goods_name": d["goods_name"],
            "goods_images": image,
            "price_id": d["price_id"],
            "num": d["num"],
            "sale_price": d["sale_price"],
            "total_price": d["subtotal"],
        })

    order_packages = []
    for d in calc["packages"]:
        pkg_goods = []
        for ig in d["goods_infos"]:
            image = await repo.get_goods_image(conn, ig["goods_id"])
            pkg_goods.append({
                "goods_id": ig["goods_id"],
                "goods_name": ig["goods_name"],
                "goods_images": image,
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

    await repo.insert_order(
        conn,
        order_code=order_code,
        site_id=req.site_id,
        total_price=calc["total_price"],
        pay_time=pay_time,
        user_name=req.user_name,
        goods=order_goods,
        packages=order_packages,
    )

    return {"order_id": order_code, "order_code": order_code}
