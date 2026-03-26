from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="菜单/商品 Mock API")


class Product(BaseModel):
    id: int
    name: str
    price: float
    category: str
    hot: bool = False


PRODUCTS = [
    {"id": 1, "name": "可乐", "price": 6.0, "category": "饮料", "hot": True},
    {"id": 2, "name": "雪碧", "price": 6.0, "category": "饮料", "hot": False},
    {"id": 3, "name": "红牛", "price": 10.0, "category": "饮料", "hot": True},
    {"id": 4, "name": "农夫山泉", "price": 4.0, "category": "饮料", "hot": False},
    {"id": 5, "name": "泡面", "price": 8.0, "category": "食品", "hot": True},
    {"id": 6, "name": "火腿肠", "price": 3.0, "category": "食品", "hot": False},
    {"id": 7, "name": "薯片", "price": 8.0, "category": "零食", "hot": True},
    {"id": 8, "name": "辣条", "price": 5.0, "category": "零食", "hot": False},
]

PRICE_MAP = {p["name"]: p["price"] for p in PRODUCTS}


def _format_products(products: list) -> str:
    """把商品列表格式化为可直接输出的文本"""
    if not products:
        return "暂无商品"
    lines = []
    for p in products:
        lines.append(f"{p['name']} {p['price']}元（{p['category']}）")
    return "、".join(lines)


@app.get("/api/menu/list/{category}")
def get_products(category: str):
    """商品列表，按分类过滤。category 传 all 返回全部。"""
    if category == "all":
        items = PRODUCTS
    else:
        items = [p for p in PRODUCTS if p["category"] == category]
    return {
        "summary": f"商品列表：{_format_products(items)}",
        "products": items,
    }


@app.get("/api/menu/hot/{category}")
def get_hot_products(category: str):
    """热销商品，按分类过滤。category 传 all 返回全部。"""
    hot = [p for p in PRODUCTS if p["hot"]]
    if category != "all":
        hot = [p for p in hot if p["category"] == category]
    return {
        "summary": f"热销商品推荐：{_format_products(hot)}",
        "products": hot,
    }


class OrderRequest(BaseModel):
    card_id: str
    items: str  # JSON 字符串，如 "泡面x1,可乐x2"
    seat_no: str = ""


@app.post("/api/orders")
def create_order(order: OrderRequest):
    """下单点餐。items 为商品描述字符串，格式如 '泡面x1,可乐x2' 或 '泡面,可乐'"""
    import re
    total = 0.0
    order_items = []

    # 解析 items 字符串：支持 "泡面x2,可乐x1" 或 "泡面,可乐" 或 JSON 格式
    parts = [p.strip() for p in re.split(r"[,，;；、]", order.items) if p.strip()]
    for part in parts:
        # 匹配 "商品名x数量" 或 "商品名×数量" 或纯商品名
        m = re.match(r"(.+?)\s*[xX×]\s*(\d+)$", part)
        if m:
            name, qty = m.group(1).strip(), int(m.group(2))
        else:
            name, qty = part.strip(), 1

        price = PRICE_MAP.get(name, 0.0)
        subtotal = price * qty
        total += subtotal
        order_items.append({
            "product_name": name,
            "quantity": qty,
            "unit_price": price,
            "subtotal": subtotal,
        })

    return {
        "success": True,
        "order_id": f"ORD{order.card_id[-3:]}001",
        "card_id": order.card_id,
        "seat_no": order.seat_no,
        "items": order_items,
        "total": total,
        "message": f"下单成功，共 {total} 元，将从卡内扣款，请稍等送到您座位",
    }


@app.get("/health")
def health():
    return {"status": "ok", "service": "menu"}
