"""billing adapter 业务逻辑 — 分→元、摘要拼接、上游错误归一。"""
from __future__ import annotations

from datetime import datetime

from .constants import ACCOUNT_TYPE_CN, BUSI_TYPE_CN


def fen2yuan(fen) -> float:
    if fen is None:
        return 0.0
    return round(int(fen) / 100, 2)


def fmt_yuan(v) -> str:
    """52.0 → '52'，52.5 → '52.5'。上游失败兜底 '0'。"""
    try:
        return str(int(v)) if float(v) == int(float(v)) else str(v)
    except (TypeError, ValueError):
        return "0"


def _fmt_amt(a: float) -> str:
    return f"{int(a)}元" if a == int(a) else f"{a}元"


def build_balance_summary(raw: dict, paper_id: str) -> dict:
    """把 /queryBalance 原始响应拼成 Agent 友好格式。"""
    if raw["code"] != 200 or not raw.get("data") or raw["data"].get("status") != "0":
        if raw["code"] == 400:
            return {
                "summary": "你当前不在线，上机后才能查余额",
                "paper_id": paper_id,
                "online": False,
            }
        return {
            "summary": "系统开小差了，去前台问一下吧",
            "paper_id": paper_id,
            "online": False,
        }

    d = raw["data"]
    cash = fen2yuan(d["cash_balance"])
    fee = fen2yuan(d["fee_balance"])
    total = round(cash + fee, 2)
    area = d.get("area_name", "")

    return {
        "summary": f"余额{fmt_yuan(total)}元（现金{fmt_yuan(cash)}元+网费{fmt_yuan(fee)}元），当前在{area}区",
        "total_balance": total,
        "cash_balance": cash,
        "fee_balance": fee,
        "area_name": area,
        "area_id": d.get("area_id", ""),
        "paper_id": paper_id,
        "online": True,
    }


def build_consume_summary(raw: dict) -> dict:
    if raw["code"] != 200 or not raw.get("data"):
        return {"summary": "暂无消费记录", "records": [], "total_count": 0}

    items: list[dict] = []
    for r in raw["data"]:
        if r.get("create_time"):
            dt = datetime.fromtimestamp(r["create_time"])
            t = f"{dt.month}月{dt.day}号{dt.hour}:{dt.minute:02d}"
        else:
            t = ""
        busi = BUSI_TYPE_CN.get(r.get("busi_type"), f"类型{r.get('busi_type', '?')}")
        acct = ACCOUNT_TYPE_CN.get(r.get("account_type"), "")
        amt = fen2yuan(r.get("amount", 0))
        items.append({
            "time": t,
            "type": busi,
            "account": acct,
            "amount": amt,
            "note": r.get("note", ""),
        })

    lines = [f"{i['time']} {i['type']} {_fmt_amt(i['amount'])}" for i in items[:10]]
    total = round(sum(abs(i["amount"]) for i in items), 2)

    return {
        "summary": (
            f"最近{len(items)}笔记录：{'；'.join(lines)}。合计{fmt_yuan(total)}元"
            if items else "暂无消费记录"
        ),
        "records": items,
        "total_count": len(items),
    }


def build_package_summary(raw: dict) -> dict:
    if raw["code"] != 200 or not raw.get("data"):
        return {"summary": "暂无可用套餐", "packages": []}

    items: list[dict] = []
    for p in raw["data"]:
        price = fen2yuan(p.get("money", 0))
        name = p.get("combo_name", "")
        time_desc = ""
        if p.get("package_time_type") == 2 and p.get("start_time_str"):
            time_desc = f"({p['start_time_str']}-{p['end_time_str']})"
        elif p.get("minute"):
            hours = p["minute"] / 60
            time_desc = f"({hours:.0f}小时)" if hours == int(hours) else f"({p['minute']}分钟)"
        items.append({"name": name, "price": price, "time_desc": time_desc})

    lines = [f"{i['name']}{i['price']}元{i['time_desc']}" for i in items]

    return {
        "summary": f"可用套餐：{'、'.join(lines)}" if items else "暂无可用套餐",
        "packages": items,
    }
