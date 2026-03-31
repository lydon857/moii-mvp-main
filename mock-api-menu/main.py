"""
菜单/商品 Mock API — PostgreSQL 版
对接 pclaw_products / pclaw_orders 表，下单时扣减 pclaw_users 余额（跨服务联动）
"""

import json
import os
from datetime import datetime
from decimal import Decimal

import asyncpg
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="菜单/商品 Mock API")

# ── 数据库配置 ──────────────────────────────────────────
DB_HOST = os.getenv("DB_HOST", "db_postgres")
DB_PORT = int(os.getenv("DB_PORT", 5432))
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "difyai123456")
DB_NAME = os.getenv("DB_NAME", "dify")

pool: asyncpg.Pool | None = None

# ── DDL ─────────────────────────────────────────────────
DDL = """
CREATE TABLE IF NOT EXISTS pclaw_products (
    id SERIAL PRIMARY KEY,
    name VARCHAR(64) NOT NULL,
    category VARCHAR(32) NOT NULL,
    price DECIMAL(10,2) NOT NULL,
    member_price DECIMAL(10,2),
    description TEXT DEFAULT '',
    is_hot BOOLEAN DEFAULT FALSE,
    available BOOLEAN DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS pclaw_orders (
    id SERIAL PRIMARY KEY,
    order_no VARCHAR(32) UNIQUE NOT NULL,
    card_id VARCHAR(128) NOT NULL,
    machine_id VARCHAR(32) DEFAULT '',
    items JSONB NOT NULL,
    total_amount DECIMAL(10,2) NOT NULL,
    status VARCHAR(16) DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT NOW()
);
"""

SEED = """
INSERT INTO pclaw_products (name, category, price, is_hot) VALUES
    ('可乐',   '饮品', 6.00,  TRUE),
    ('雪碧',   '饮品', 6.00,  FALSE),
    ('红牛',   '饮品', 8.00,  TRUE),
    ('脉动',   '饮品', 6.00,  FALSE),
    ('矿泉水', '饮品', 3.00,  FALSE),
    ('奶茶',   '饮品', 12.00, FALSE),
    ('咖啡',   '饮品', 5.00,  FALSE),
    ('柠檬茶', '饮品', 8.00,  FALSE),
    ('泡面',   '小吃', 8.00,  TRUE),
    ('火腿肠', '小吃', 3.00,  FALSE),
    ('薯片',   '小吃', 10.00, TRUE),
    ('辣条',   '小吃', 5.00,  FALSE),
    ('面包',   '小吃', 6.00,  FALSE),
    ('鸡爪',   '小吃', 12.00, FALSE),
    ('炒饭',   '简餐', 15.00, FALSE),
    ('炒面',   '简餐', 15.00, FALSE),
    ('鸡排饭', '简餐', 18.00, FALSE),
    ('汉堡套餐','简餐', 20.00, FALSE)
ON CONFLICT DO NOTHING;
"""


# ── 启动 / 关闭 ────────────────────────────────────────
async def init_db():
    global pool
    pool = await asyncpg.create_pool(
        host=DB_HOST, port=DB_PORT,
        user=DB_USER, password=DB_PASSWORD,
        database=DB_NAME,
        min_size=2, max_size=10,
    )
    async with pool.acquire() as conn:
        await conn.execute(DDL)
        # 只在表为空时 seed
        count = await conn.fetchval("SELECT COUNT(*) FROM pclaw_products")
        if count == 0:
            await conn.execute(SEED)


@app.on_event("startup")
async def startup():
    await init_db()


@app.on_event("shutdown")
async def shutdown():
    if pool:
        await pool.close()


# ── 工具函数 ────────────────────────────────────────────
def _row_to_dict(row: asyncpg.Record) -> dict:
    d = dict(row)
    for k, v in d.items():
        if isinstance(v, Decimal):
            d[k] = float(v)
    return d


def _format_products(products: list[dict]) -> str:
    if not products:
        return "暂无商品"
    return "、".join(f"{p['name']}{p['price']}元" for p in products)


# ── API 端点 ────────────────────────────────────────────

@app.get("/api/products", operation_id="product_list")
async def product_list(category: str = "all"):
    """
    商品列表，按分类过滤。category 传 all 返回全部。
    operationId: product_list
    """
    async with pool.acquire() as conn:
        if category == "all":
            rows = await conn.fetch(
                "SELECT id, name, category, price, member_price, description, is_hot, available "
                "FROM pclaw_products WHERE available = TRUE ORDER BY id"
            )
        else:
            rows = await conn.fetch(
                "SELECT id, name, category, price, member_price, description, is_hot, available "
                "FROM pclaw_products WHERE available = TRUE AND category = $1 ORDER BY id",
                category,
            )
    products = [_row_to_dict(r) for r in rows]
    return {
        "summary": f"商品列表：{_format_products(products)}",
        "products": products,
    }


@app.get("/api/products/hot", operation_id="hot_products")
async def hot_products(category: str = "all"):
    """
    热销商品，按分类过滤。category 传 all 返回全部热销。
    operationId: hot_products
    """
    async with pool.acquire() as conn:
        if category == "all":
            rows = await conn.fetch(
                "SELECT id, name, category, price, member_price, description, is_hot, available "
                "FROM pclaw_products WHERE available = TRUE AND is_hot = TRUE ORDER BY id"
            )
        else:
            rows = await conn.fetch(
                "SELECT id, name, category, price, member_price, description, is_hot, available "
                "FROM pclaw_products WHERE available = TRUE AND is_hot = TRUE AND category = $1 ORDER BY id",
                category,
            )
    products = [_row_to_dict(r) for r in rows]
    return {
        "summary": f"热销商品：{_format_products(products)}",
        "products": products,
    }


class OrderRequest(BaseModel):
    card_id: str
    items: str  # JSON 字符串，如 '[{"name":"可乐","qty":1}]'
    seat_no: str = ""


@app.post("/api/order", operation_id="create_order")
async def create_order(order: OrderRequest):
    """
    下单点餐。创建订单 + 扣减余额 + 记录消费。
    operationId: create_order
    """
    # 1. 解析 items
    try:
        item_list = json.loads(order.items)
    except (json.JSONDecodeError, TypeError):
        return {"summary": "下单失败：items 格式错误，请传 JSON 数组，如 [{\"name\":\"可乐\",\"qty\":1}]"}

    if not item_list:
        return {"summary": "下单失败：商品列表为空"}

    async with pool.acquire() as conn:
        # 2. 查询每个商品价格并计算总价
        order_items = []
        total = Decimal("0")
        for item in item_list:
            name = item.get("name", "")
            qty = int(item.get("qty", 1))
            row = await conn.fetchrow(
                "SELECT price FROM pclaw_products WHERE name = $1 AND available = TRUE",
                name,
            )
            if not row:
                return {"summary": f"下单失败：商品「{name}」不存在或已下架"}
            price = row["price"]
            subtotal = price * qty
            total += subtotal
            order_items.append({
                "name": name,
                "qty": qty,
                "unit_price": float(price),
                "subtotal": float(subtotal),
            })

        # 3. 查询用户余额
        user = await conn.fetchrow(
            "SELECT cash_balance, reward_balance FROM pclaw_users WHERE card_id = $1",
            order.card_id,
        )
        if not user:
            return {"summary": f"下单失败：用户 {order.card_id} 不存在，请先注册"}

        cash = user["cash_balance"]
        reward = user["reward_balance"]
        available = cash + reward

        if available < total:
            return {
                "summary": f"下单失败：余额不足。需要{float(total)}元，当前余额{float(available)}元（网费{float(cash)}元+奖励{float(reward)}元），请先充值",
            }

        # 4. 扣款：优先扣 cash，不够再扣 reward
        cash_deduct = min(cash, total)
        reward_deduct = total - cash_deduct

        # 5. 在事务中完成扣款 + 插入订单 + 记录消费
        order_no = f"ORD{datetime.now().strftime('%Y%m%d%H%M%S%f')}"

        async with conn.transaction():
            # 扣减余额
            await conn.execute(
                "UPDATE pclaw_users SET cash_balance = cash_balance - $1, "
                "reward_balance = reward_balance - $2, updated_at = NOW() "
                "WHERE card_id = $3",
                cash_deduct, reward_deduct, order.card_id,
            )

            # 插入订单
            await conn.execute(
                "INSERT INTO pclaw_orders (order_no, card_id, machine_id, items, total_amount, status) "
                "VALUES ($1, $2, $3, $4::jsonb, $5, 'pending')",
                order_no, order.card_id, order.seat_no,
                json.dumps(order_items, ensure_ascii=False),
                total,
            )

            # 插入消费记录（每个商品一条）
            for oi in order_items:
                await conn.execute(
                    "INSERT INTO pclaw_consumption (card_id, item, amount, category) "
                    "VALUES ($1, $2, $3, '餐饮')",
                    order.card_id, oi["name"], Decimal(str(oi["subtotal"])),
                )

    items_desc = "、".join(f"{oi['name']}x{oi['qty']}" for oi in order_items)
    return {
        "summary": f"下单成功！{items_desc}，共{float(total)}元，已从余额扣除",
        "order_no": order_no,
        "total": float(total),
        "items": order_items,
        "card_id": order.card_id,
        "seat_no": order.seat_no,
    }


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
