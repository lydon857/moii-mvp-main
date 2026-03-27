"""
8圈计费系统 Adapter — 对接真实 8 圈 API，对 Dify 暴露标准化接口
当前模式：Mock（返回模拟数据），设置 REAL_API_HOST 后自动切换为代理真实 8 圈
"""

import os
from datetime import datetime

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(
    title="8圈计费系统 API",
    description="对接8圈计费系统：用户信息、余额查询、消费记录、套餐查询",
    version="v2.0.0",
)

# ── 配置 ──────────────────────────────────────────────
REAL_API_HOST = os.getenv("REAL_API_HOST", "")  # 空=Mock模式，填了=代理到真实8圈
SITE_ID = os.getenv("SITE_ID", "5009990074")


# ── 请求模型（对齐 8 圈真实接口）────────────────────────

class UserInfoRequest(BaseModel):
    site_id: str = SITE_ID
    user_card_md5: str = Field(description="用户标识，如 Y-D5C973214C71C17C2969D61D7A070914-UC")


# ── Mock 数据 ─────────────────────────────────────────

MOCK_USERS = {
    "Y-D5C973214C71C17C2969D61D7A070914-UC": {
        "user_card_md5": "Y-D5C973214C71C17C2969D61D7A070914-UC",
        "user_name": "李斯",
        "sex": 1,
        "note": "",
        "account_level": 0,
        "create_time": "2025-11-15 17:51:59",
        "coupon": [{"_id": 2, "coupon_name": "租赁优惠券-计时-全部时长"}],
    },
    "CARD001": {
        "user_card_md5": "CARD001",
        "user_name": "张三",
        "sex": 1,
        "note": "金卡VIP",
        "account_level": 2,
        "create_time": "2023-08-15 10:00:00",
        "coupon": [
            {"_id": 1, "coupon_name": "通宵5元优惠券"},
            {"_id": 3, "coupon_name": "可乐兑换券"},
        ],
    },
    "CARD002": {
        "user_card_md5": "CARD002",
        "user_name": "王五",
        "sex": 1,
        "note": "",
        "account_level": 1,
        "create_time": "2024-06-20 14:30:00",
        "coupon": [],
    },
}

MOCK_BALANCES = {
    "CARD001": {"total": 50.5, "cash": 42.0, "reward": 8.5},
    "CARD002": {"total": 120.0, "cash": 100.0, "reward": 20.0},
}

MOCK_RECORDS = {
    "CARD001": [
        {"time": "2026-03-27 14:30", "item": "上机-电竞区", "amount": 8.0, "category": "上网"},
        {"time": "2026-03-27 15:00", "item": "可乐", "amount": 6.0, "category": "餐饮"},
        {"time": "2026-03-27 16:00", "item": "泡面", "amount": 8.0, "category": "餐饮"},
    ],
    "CARD002": [
        {"time": "2026-03-27 13:00", "item": "上机-普通区", "amount": 5.0, "category": "上网"},
    ],
}

MOCK_PACKAGES = [
    {"name": "普通区-小时卡", "price": 5.0, "unit": "小时", "zone": "普通区"},
    {"name": "电竞区-小时卡", "price": 8.0, "unit": "小时", "zone": "电竞区"},
    {"name": "VIP包间-小时卡", "price": 15.0, "unit": "小时", "zone": "VIP包间"},
    {"name": "普通区-通宵", "price": 30.0, "unit": "晚", "zone": "普通区", "description": "22:00-08:00"},
    {"name": "电竞区-通宵", "price": 45.0, "unit": "晚", "zone": "电竞区", "description": "22:00-08:00"},
    {"name": "VIP包间-通宵", "price": 80.0, "unit": "晚", "zone": "VIP包间", "description": "22:00-08:00"},
    {"name": "4小时包", "price": 15.0, "unit": "4小时", "zone": "普通区"},
    {"name": "全天卡", "price": 25.0, "unit": "天", "zone": "普通区", "description": "8小时"},
]

MOCK_SESSIONS = {
    "PC003": {
        "machine_id": "PC003", "card_id": "CARD001", "username": "张三",
        "login_time": "2026-03-27 14:00", "zone": "电竞区",
        "status": "online", "duration_minutes": 180, "hourly_rate": 8.0,
    },
}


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

    user = MOCK_USERS.get(req.user_card_md5)
    if not user:
        return {"code": 404, "msg": "用户不存在", "data": None}
    return {"code": 200, "msg": "success", "data": user}


@app.get("/api/balance/{card_id}")
async def get_balance(card_id: str):
    """查询会员余额。返回总余额、网费余额、奖励余额、预计剩余时长。"""
    b = MOCK_BALANCES.get(card_id, {"total": 0, "cash": 0, "reward": 0})
    rate = 5.0
    remaining = round(b["total"] / rate, 1) if rate > 0 else 0
    return {
        "summary": f"会员卡{card_id}余额{b['total']}元（网费{b['cash']}元+奖励{b['reward']}元），按{rate}元/时还能用约{remaining}小时",
        "total_balance": b["total"],
        "cash_balance": b["cash"],
        "reward_balance": b["reward"],
        "estimated_remaining_hours": remaining,
        "card_id": card_id,
    }


@app.get("/api/consume/{card_id}")
async def get_consume_records(card_id: str, days: int = 7, limit: int = 20):
    """查询消费记录。返回最近N天的消费明细。"""
    records = MOCK_RECORDS.get(card_id, [])[:limit]
    total = sum(r["amount"] for r in records)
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
    lines = [f"{p['name']}{p['price']}元/{p['unit']}" for p in MOCK_PACKAGES]
    return {
        "summary": f"上网套餐：{'、'.join(lines)}",
        "packages": MOCK_PACKAGES,
    }


@app.get("/api/session/{machine_id}")
async def get_current_session(machine_id: str):
    """根据机器号查询当前上机用户。返回卡号、用户名、区域、时长、费率。"""
    session = MOCK_SESSIONS.get(machine_id)
    if not session:
        return {
            "summary": f"机器{machine_id}当前没有用户在线",
            "machine_id": machine_id, "status": "offline", "card_id": None,
        }
    return {
        "summary": f"机器{machine_id}当前用户：{session['username']}，卡号{session['card_id']}，{session['zone']}，已上机{session['duration_minutes']}分钟",
        **session,
    }


@app.get("/health")
async def health():
    mode = "real" if REAL_API_HOST else "mock"
    return {"status": "ok", "service": "billing", "mode": mode, "site_id": SITE_ID}
