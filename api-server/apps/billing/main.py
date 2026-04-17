"""
8圈计费 Adapter — 代理真实 8 圈 HTTP API，对 Dify Agent 暴露友好接口
真实 8 圈接口文档：knowledge-base/api/FEE_HTTP_API.md

架构：Dify Agent → GET /api/balance/{paper_id} → Adapter → POST /queryBalance → 8圈(4544)
      Adapter 负责：分→元转换 + 生成自然语言 summary + 错误兜底

环境变量：
  FEE_API_HOST: 8 圈计费服务地址（从 .env 配置）
"""

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from pydantic import BaseModel, Field

from core.app_factory import create_app
from core.health import add_health_endpoint
from core.http import call_upstream, close_client

# ── 配置 ──────────────────────────────────────────────
FEE_API_HOST = os.getenv("FEE_API_HOST", "")

logger = logging.getLogger("billing")


# ── 辅助 ──────────────────────────────────────────────

def fen2yuan(fen) -> float:
    """分转元"""
    if fen is None:
        return 0.0
    return round(int(fen) / 100, 2)


def fmt_yuan(v) -> str:
    """元格式化：整数不带小数点（52.0→'52'，52.5→'52.5'）"""
    try:
        return str(int(v)) if float(v) == int(float(v)) else str(v)
    except (TypeError, ValueError):
        return "0"


async def call_fee_api(path: str, body: dict) -> dict:
    return await call_upstream(FEE_API_HOST, path, body, retries=2, error_code=502)


# ── Lifespan ──────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_client()


# ── App ───────────────────────────────────────────────
app = create_app(
    title="8圈计费系统 Adapter",
    description="代理真实8圈计费接口，对Dify Agent暴露友好格式（分→元 + summary）",
    version="v4.0.0",
    lifespan=lifespan,
)
add_health_endpoint(
    app,
    service="billing-adapter",
    upstream_url=FEE_API_HOST,
    upstream_path="/queryBalance",
)


# ── Agent 调用的接口（POST body + summary）──────────────


class BalanceRequest(BaseModel):
    paper_id: str = Field(description="会员ID")


class ConsumeRequest(BaseModel):
    paper_id: str = Field(description="会员ID")
    limit: int = Field(default=20, description="查询条数，默认20")


class PackageRequest(BaseModel):
    paper_id: str = Field(default="", description="会员ID，用于确定会员等级")
    area_id: str = Field(default="", description="区域ID，用于筛选套餐")


@app.post("/api/balance", operation_id="balance_query")
async def query_balance(req: BalanceRequest):
    """查询余额。Agent 调用，自动分→元 + 生成 summary。"""
    raw = await call_fee_api("/queryBalance", {"paper_id": req.paper_id})

    if raw["code"] != 200 or not raw.get("data") or raw["data"].get("status") != "0":
        logger.warning(
            "[balance] 8圈异常: paper_id=%s code=%s msg=%s data=%s",
            req.paper_id, raw.get("code"), raw.get("msg"), raw.get("data"),
        )
        if raw["code"] == 400:
            return {"summary": "你当前不在线，上机后才能查余额", "paper_id": req.paper_id, "online": False}
        return {"summary": "系统开小差了，去前台问一下吧", "paper_id": req.paper_id, "online": False}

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
        "paper_id": req.paper_id,
        "online": True,
    }


@app.post("/api/consume", operation_id="consume_query")
async def query_consume(req: ConsumeRequest):
    """查询消费流水。Agent 调用，自动分→元 + 时间戳→可读时间。"""
    raw = await call_fee_api("/queryConsumeLog", {"paper_id": req.paper_id, "limit": req.limit})

    # 兜底：8圈接口在某些 limit 值下会返回空，用默认值重试
    if raw["code"] == 200 and not raw.get("data") and req.limit != 50:
        raw = await call_fee_api("/queryConsumeLog", {"paper_id": req.paper_id})

    if raw["code"] != 200 or not raw.get("data"):
        return {"summary": "暂无消费记录", "records": [], "total_count": 0}

    busi_map = {1: "上机扣费", 2: "商品消费", 3: "套餐购买", 6: "充值", 7: "退款"}
    acct_map = {0: "现金", 1: "赠送", 2: "网费"}

    items = []
    for r in raw["data"]:
        if r.get("create_time"):
            dt = datetime.fromtimestamp(r["create_time"])
            t = f"{dt.month}月{dt.day}号{dt.hour}:{dt.minute:02d}"
        else:
            t = ""
        busi = busi_map.get(r.get("busi_type"), f"类型{r.get('busi_type', '?')}")
        acct = acct_map.get(r.get("account_type"), "")
        amt = fen2yuan(r.get("amount", 0))
        items.append({
            "time": t,
            "type": busi,
            "account": acct,
            "amount": amt,
            "note": r.get("note", ""),
        })

    def _fmt_amt(a):
        return f"{int(a)}元" if a == int(a) else f"{a}元"
    lines = [f"{i['time']} {i['type']} {_fmt_amt(i['amount'])}" for i in items[:10]]
    total = round(sum(abs(i["amount"]) for i in items), 2)

    return {
        "summary": f"最近{len(items)}笔记录：{'；'.join(lines)}。合计{fmt_yuan(total)}元" if items else "暂无消费记录",
        "records": items,
        "total_count": len(items),
    }


@app.post("/api/package", operation_id="package_query")
async def query_package(req: PackageRequest):
    """查询套餐。Agent 调用，自动分→元 + 生成可读描述。"""
    body = {}
    if req.paper_id and req.paper_id != "default":
        body["paper_id"] = req.paper_id
        if not req.area_id:
            balance_raw = await call_fee_api("/queryBalance", {"paper_id": req.paper_id})
            if balance_raw["code"] == 200 and balance_raw.get("data", {}).get("status") == "0":
                body["area_id"] = balance_raw["data"].get("area_id", "")
    if req.area_id:
        body["area_id"] = req.area_id

    raw = await call_fee_api("/queryPackageList", body)

    if raw["code"] != 200 or not raw.get("data"):
        return {"summary": "暂无可用套餐", "packages": []}

    items = []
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


# ── 8 圈原始接口透传（供调试/其他服务直接调用）────────

@app.post("/queryBalance", operation_id="raw_balance")
async def proxy_query_balance(body: dict):
    """透传 8 圈 queryBalance 原始接口"""
    return await call_fee_api("/queryBalance", body)

@app.post("/queryConsumeLog", operation_id="raw_consume")
async def proxy_query_consume_log(body: dict):
    """透传 8 圈 queryConsumeLog 原始接口"""
    return await call_fee_api("/queryConsumeLog", body)

@app.post("/queryPackageList", operation_id="raw_package")
async def proxy_query_package_list(body: dict):
    """透传 8 圈 queryPackageList 原始接口"""
    return await call_fee_api("/queryPackageList", body)
