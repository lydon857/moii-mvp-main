from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="8圈计费系统 Mock API")


class BalanceResponse(BaseModel):
    balance: float
    username: str
    card_id: str


@app.get("/api/balance/{card_id}")
def get_balance(card_id: str):
    """查询会员余额"""
    return {
        "summary": f"会员卡{card_id}的余额为50.5元，用户名：测试用户。（当前会话卡号：{card_id}，后续查询可直接使用此卡号）",
        "balance": 50.5,
        "username": "测试用户",
        "card_id": card_id,
    }


@app.get("/api/consume/{card_id}")
def get_consume_records(card_id: str):
    """查询消费记录"""
    records = [
        {"time": "2026-03-23 14:30", "item": "上机", "amount": 8.0},
        {"time": "2026-03-23 15:00", "item": "可乐", "amount": 6.0},
        {"time": "2026-03-23 16:00", "item": "泡面", "amount": 8.0},
    ]
    lines = [f"{r['time']} {r['item']} {r['amount']}元" for r in records]
    return {
        "summary": f"会员卡{card_id}的消费记录：{'；'.join(lines)}。共消费{sum(r['amount'] for r in records)}元。（当前会话卡号：{card_id}）",
        "records": records,
    }


@app.get("/api/package/{card_id}")
def get_packages(card_id: str):
    """查询套餐"""
    packages = [
        {"name": "5元/小时", "price": 5.0, "unit": "小时"},
        {"name": "30元/包夜", "price": 30.0, "unit": "晚"},
        {"name": "50元/10小时", "price": 50.0, "unit": "10小时"},
    ]
    return {
        "summary": "上网套餐：5元/小时、30元/包夜（22:00-08:00）、50元/10小时",
        "packages": packages,
    }


@app.get("/api/session/{machine_id}")
def get_current_session(machine_id: str):
    """根据机器号查询当前上机用户"""
    return {
        "summary": f"机器{machine_id}当前用户：张三，卡号CARD001",
        "machine_id": machine_id,
        "card_id": "CARD001",
        "username": "张三",
        "login_time": "2026-03-25 14:00",
        "status": "online",
    }


@app.get("/health")
def health():
    return {"status": "ok", "service": "billing"}
