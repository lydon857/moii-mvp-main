"""
8圈计费系统 Adapter — 对接真实 8 圈 API，对 Dify 暴露标准化接口
双模式：REAL_API_HOST 为空 = DB 模式（PostgreSQL），填了 = 代理真实 8 圈
"""

import os
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal

import asyncpg
import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field

# ── 配置 ──────────────────────────────────────────────
DB_HOST = os.getenv("DB_HOST", "db_postgres")
DB_PORT = int(os.getenv("DB_PORT", 5432))
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "difyai123456")
DB_NAME = os.getenv("DB_NAME", "dify")
REAL_API_HOST = os.getenv("REAL_API_HOST", "")  # 空=DB模式，填了=代理到真实8圈
SITE_ID = os.getenv("SITE_ID", "5009990074")

pool: asyncpg.Pool | None = None

# ── DDL & Seed ────────────────────────────────────────

DDL = """
CREATE TABLE IF NOT EXISTS pclaw_users (
    card_id VARCHAR(128) PRIMARY KEY,
    user_name VARCHAR(64) NOT NULL,
    sex INT DEFAULT 0,
    note TEXT DEFAULT '',
    account_level INT DEFAULT 0,
    cash_balance DECIMAL(10,2) DEFAULT 0,
    reward_balance DECIMAL(10,2) DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS pclaw_consumption (
    id SERIAL PRIMARY KEY,
    card_id VARCHAR(128) NOT NULL,
    item VARCHAR(128) NOT NULL,
    amount DECIMAL(10,2) NOT NULL,
    category VARCHAR(32) DEFAULT '其他',
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS pclaw_sessions (
    machine_id VARCHAR(32) PRIMARY KEY,
    card_id VARCHAR(128),
    user_name VARCHAR(64),
    zone VARCHAR(32) DEFAULT '普通区',
    hourly_rate DECIMAL(10,2) DEFAULT 5.0,
    login_time TIMESTAMP,
    status VARCHAR(16) DEFAULT 'offline'
);

CREATE TABLE IF NOT EXISTS pclaw_packages (
    id SERIAL PRIMARY KEY,
    name VARCHAR(64) NOT NULL,
    price DECIMAL(10,2) NOT NULL,
    unit VARCHAR(16) NOT NULL,
    zone VARCHAR(32) DEFAULT '',
    description TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS pclaw_coupons (
    id SERIAL PRIMARY KEY,
    card_id VARCHAR(128) NOT NULL,
    coupon_name VARCHAR(128) NOT NULL,
    status VARCHAR(16) DEFAULT 'active'
);
"""

SEED = """
-- users
INSERT INTO pclaw_users (card_id, user_name, sex, note, account_level, cash_balance, reward_balance)
VALUES
    ('CARD001', '张三', 1, '金卡VIP', 2, 42.00, 8.50),
    ('CARD002', '王五', 1, '', 0, 100.00, 20.00),
    ('Y-D5C973214C71C17C2969D61D7A070914-UC', '李斯', 1, '', 0, 30.00, 5.00)
ON CONFLICT (card_id) DO NOTHING;

-- consumption
INSERT INTO pclaw_consumption (card_id, item, amount, category, created_at) VALUES
    ('CARD001', '上机-电竞区', 8.00, '上网', NOW() - INTERVAL '3 hours'),
    ('CARD001', '可乐', 6.00, '餐饮', NOW() - INTERVAL '2.5 hours'),
    ('CARD001', '泡面', 8.00, '餐饮', NOW() - INTERVAL '2 hours'),
    ('CARD001', '矿泉水', 3.00, '餐饮', NOW() - INTERVAL '1.5 hours'),
    ('CARD001', '上机续费-电竞区', 8.00, '上网', NOW() - INTERVAL '1 hour'),
    ('CARD002', '上机-普通区', 5.00, '上网', NOW() - INTERVAL '4 hours')
ON CONFLICT DO NOTHING;

-- sessions
INSERT INTO pclaw_sessions (machine_id, card_id, user_name, zone, hourly_rate, login_time, status) VALUES
    ('PC003', 'CARD001', '张三', '电竞区', 8.00, NOW() - INTERVAL '3 hours', 'online'),
    ('PC045', 'CARD002', '王五', '普通区', 5.00, NOW() - INTERVAL '4 hours', 'online')
ON CONFLICT (machine_id) DO NOTHING;

-- packages
INSERT INTO pclaw_packages (name, price, unit, zone, description) VALUES
    ('普通区-小时卡', 5.00, '小时', '普通区', ''),
    ('电竞区-小时卡', 8.00, '小时', '电竞区', ''),
    ('VIP包间-小时卡', 15.00, '小时', 'VIP包间', ''),
    ('普通区-通宵', 30.00, '晚', '普通区', '22:00-08:00'),
    ('电竞区-通宵', 45.00, '晚', '电竞区', '22:00-08:00'),
    ('VIP包间-通宵', 80.00, '晚', 'VIP包间', '22:00-08:00'),
    ('4小时包', 15.00, '4小时', '普通区', ''),
    ('全天卡', 25.00, '天', '普通区', '8小时')
ON CONFLICT DO NOTHING;

-- coupons
INSERT INTO pclaw_coupons (card_id, coupon_name, status) VALUES
    ('CARD001', '通宵5元优惠券', 'active'),
    ('CARD001', '可乐兑换券', 'active'),
    ('CARD001', '租赁优惠券-计时-全部时长', 'active')
ON CONFLICT DO NOTHING;
"""


async def init_db():
    """Create tables and seed initial data."""
    global pool
    pool = await asyncpg.create_pool(
        host=DB_HOST, port=DB_PORT, user=DB_USER,
        password=DB_PASSWORD, database=DB_NAME,
        min_size=2, max_size=10,
    )
    async with pool.acquire() as conn:
        await conn.execute(DDL)
        await conn.execute(SEED)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not REAL_API_HOST:
        await init_db()
    yield
    if pool:
        await pool.close()


app = FastAPI(
    title="8圈计费系统 API",
    description="对接8圈计费系统：用户信息、余额查询、消费记录、套餐查询",
    version="v3.0.0",
    lifespan=lifespan,
)


# ── 请求模型 ──────────────────────────────────────────

class UserInfoRequest(BaseModel):
    site_id: str = SITE_ID
    user_card_md5: str = Field(description="用户标识，如 Y-D5C973214C71C17C2969D61D7A070914-UC")


# ── 辅助函数 ──────────────────────────────────────────

def _dec(v) -> float:
    """Convert Decimal / None to float."""
    if v is None:
        return 0.0
    return float(v) if isinstance(v, Decimal) else v


# ── API 端点 ──────────────────────────────────────────

@app.post("/v1/open/get_user_info")
async def get_user_info(req: UserInfoRequest):
    """
    获取用户信息（对齐8圈真实接口）。
    传入 site_id 和 user_card_md5，返回用户名、性别、会员等级、入住时间、优惠券列表。
    """
    if REAL_API_HOST:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                f"{REAL_API_HOST}/v1/open/get_user_info",
                json=req.model_dump(),
            )
            return resp.json()

    async with pool.acquire() as conn:
        user = await conn.fetchrow(
            "SELECT * FROM pclaw_users WHERE card_id = $1", req.user_card_md5
        )
        if not user:
            return {"code": 404, "msg": "用户不存在", "data": None}

        coupons = await conn.fetch(
            "SELECT id AS _id, coupon_name FROM pclaw_coupons WHERE card_id = $1 AND status = 'active'",
            req.user_card_md5,
        )

    return {
        "code": 200,
        "msg": "success",
        "data": {
            "user_card_md5": user["card_id"],
            "user_name": user["user_name"],
            "sex": user["sex"],
            "note": user["note"],
            "account_level": user["account_level"],
            "create_time": user["created_at"].strftime("%Y-%m-%d %H:%M:%S") if user["created_at"] else "",
            "coupon": [dict(r) for r in coupons],
        },
    }


@app.get("/api/balance/{card_id}")
async def get_balance(card_id: str):
    """查询会员余额。返回总余额、网费余额、奖励余额、预计剩余时长。"""
    if REAL_API_HOST:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(f"{REAL_API_HOST}/api/balance/{card_id}")
            return resp.json()

    async with pool.acquire() as conn:
        user = await conn.fetchrow(
            "SELECT cash_balance, reward_balance FROM pclaw_users WHERE card_id = $1", card_id
        )
        if not user:
            return {
                "summary": f"会员卡{card_id}不存在",
                "total_balance": 0, "cash_balance": 0, "reward_balance": 0,
                "estimated_remaining_hours": 0, "card_id": card_id,
            }

        # Check if user has an active session to get the hourly_rate
        session = await conn.fetchrow(
            "SELECT hourly_rate FROM pclaw_sessions WHERE card_id = $1 AND status = 'online'", card_id
        )

    cash = _dec(user["cash_balance"])
    reward = _dec(user["reward_balance"])
    total = round(cash + reward, 2)
    rate = _dec(session["hourly_rate"]) if session else 5.0
    remaining = round(total / rate, 1) if rate > 0 else 0

    return {
        "summary": f"会员卡{card_id}余额{total}元（网费{cash}元+奖励{reward}元），按{rate}元/时还能用约{remaining}小时",
        "total_balance": total,
        "cash_balance": cash,
        "reward_balance": reward,
        "estimated_remaining_hours": remaining,
        "card_id": card_id,
    }


@app.get("/api/consume/{card_id}")
async def get_consume_records(card_id: str, days: int = 7, limit: int = 20):
    """查询消费记录。返回最近N天的消费明细。"""
    if REAL_API_HOST:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                f"{REAL_API_HOST}/api/consume/{card_id}",
                params={"days": days, "limit": limit},
            )
            return resp.json()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT item, amount, category, created_at
            FROM pclaw_consumption
            WHERE card_id = $1 AND created_at >= NOW() - make_interval(days => $2)
            ORDER BY created_at DESC
            LIMIT $3
            """,
            card_id, days, limit,
        )

    records = [
        {
            "time": r["created_at"].strftime("%Y-%m-%d %H:%M") if r["created_at"] else "",
            "item": r["item"],
            "amount": _dec(r["amount"]),
            "category": r["category"],
        }
        for r in rows
    ]
    total = round(sum(r["amount"] for r in records), 2)
    lines = [f"{r['time']} {r['item']} {r['amount']}元" for r in records]

    return {
        "summary": f"会员卡{card_id}最近消费：{'；'.join(lines)}。共消费{total}元" if records else f"会员卡{card_id}暂无消费记录",
        "records": records,
        "total_amount": total,
        "total_count": len(records),
    }


@app.get("/api/package/{card_id}")
async def get_packages(card_id: str = "default"):
    """查询上网套餐和收费标准。"""
    if REAL_API_HOST:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(f"{REAL_API_HOST}/api/package/{card_id}")
            return resp.json()

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT name, price, unit, zone, description FROM pclaw_packages ORDER BY id"
        )

    packages = [
        {
            "name": r["name"],
            "price": _dec(r["price"]),
            "unit": r["unit"],
            "zone": r["zone"],
            "description": r["description"],
        }
        for r in rows
    ]
    lines = [f"{p['name']}{p['price']}元/{p['unit']}" for p in packages]

    return {
        "summary": f"上网套餐：{'、'.join(lines)}",
        "packages": packages,
    }


@app.get("/api/session/{machine_id}")
async def get_current_session(machine_id: str):
    """根据机器号查询当前上机用户。返回卡号、用户名、区域、时长、费率。"""
    if REAL_API_HOST:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(f"{REAL_API_HOST}/api/session/{machine_id}")
            return resp.json()

    async with pool.acquire() as conn:
        session = await conn.fetchrow(
            "SELECT * FROM pclaw_sessions WHERE machine_id = $1", machine_id
        )

    if not session or session["status"] != "online":
        return {
            "summary": f"机器{machine_id}当前没有用户在线",
            "machine_id": machine_id, "status": "offline", "card_id": None,
        }

    # Calculate duration from login_time to now
    duration_minutes = 0
    if session["login_time"]:
        delta = datetime.now() - session["login_time"]
        duration_minutes = int(delta.total_seconds() / 60)

    return {
        "summary": f"机器{machine_id}当前用户：{session['user_name']}，卡号{session['card_id']}，{session['zone']}，已上机{duration_minutes}分钟",
        "machine_id": session["machine_id"],
        "card_id": session["card_id"],
        "username": session["user_name"],
        "login_time": session["login_time"].strftime("%Y-%m-%d %H:%M") if session["login_time"] else "",
        "zone": session["zone"],
        "status": session["status"],
        "duration_minutes": duration_minutes,
        "hourly_rate": _dec(session["hourly_rate"]),
    }


@app.get("/health")
async def health():
    """健康检查，DB模式下验证数据库连接。"""
    mode = "real" if REAL_API_HOST else "db"
    result = {"status": "ok", "service": "billing", "mode": mode, "site_id": SITE_ID}

    if not REAL_API_HOST and pool:
        try:
            async with pool.acquire() as conn:
                await conn.fetchval("SELECT 1")
            result["db"] = "connected"
        except Exception as e:
            result["status"] = "degraded"
            result["db"] = str(e)

    return result
