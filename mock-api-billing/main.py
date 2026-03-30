"""
8圈计费 Adapter — 代理真实 8 圈 HTTP API，对 Dify Agent 暴露友好接口
真实 8 圈接口文档：knowledge-base/api/FEE_HTTP_API.md

架构：Dify Agent → GET /api/balance/{paper_id} → Adapter → POST /queryBalance → 8圈(4544)
      Adapter 负责：分→元转换 + 生成自然语言 summary + 错误兜底

环境变量：
  FEE_API_HOST: 8 圈计费服务地址（测试：http://192.168.1.143:4544，正式环境替换即可）
"""

import os
from datetime import datetime

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field

# ── 配置 ──────────────────────────────────────────────
FEE_API_HOST = os.getenv("FEE_API_HOST", "http://192.168.1.143:4544")

app = FastAPI(
    title="8圈计费系统 Adapter",
    description="代理真实8圈计费接口，对Dify Agent暴露友好格式（分→元 + summary）",
    version="v4.0.0",
)


# ── 辅助 ──────────────────────────────────────────────

def fen2yuan(fen) -> float:
    """分转元"""
    if fen is None:
        return 0.0
    return round(int(fen) / 100, 2)


async def call_fee_api(path: str, body: dict) -> dict:
    """调用 8 圈真实接口，统一错误处理"""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(f"{FEE_API_HOST}{path}", json=body)
            return resp.json()
    except httpx.ConnectError:
        return {"code": 500, "msg": f"8圈服务连接失败({FEE_API_HOST})", "data": None}
    except httpx.TimeoutException:
        return {"code": 500, "msg": "8圈服务响应超时", "data": None}
    except Exception as e:
        return {"code": 500, "msg": f"请求异常: {str(e)}", "data": None}


# ── Dify Agent 调用的接口（GET + summary）──────────────

@app.get("/api/balance/{paper_id}", operation_id="balance_query")
async def get_balance(paper_id: str):
    """查询余额。Dify Agent 调用，自动分→元 + 生成 summary。"""
    raw = await call_fee_api("/queryBalance", {"paper_id": paper_id})

    if raw["code"] != 200 or not raw.get("data") or raw["data"].get("status") != "0":
        msg = raw.get("msg", "查询失败")
        return {"summary": f"查询失败：{msg}（可能用户不在线）", "paper_id": paper_id, "online": False}

    d = raw["data"]
    cash = fen2yuan(d["cash_balance"])
    fee = fen2yuan(d["fee_balance"])
    total = round(cash + fee, 2)
    area = d.get("area_name", "")

    return {
        "summary": f"余额{total}元（现金{cash}元+网费{fee}元），当前在{area}区",
        "total_balance": total,
        "cash_balance": cash,
        "fee_balance": fee,
        "area_name": area,
        "area_id": d.get("area_id", ""),
        "paper_id": paper_id,
        "online": True,
    }


@app.get("/api/consume/{paper_id}", operation_id="consume_query")
async def get_consume(paper_id: str, limit: int = 20):
    """查询消费流水。Dify Agent 调用，自动分→元 + 时间戳→可读时间。"""
    raw = await call_fee_api("/queryConsumeLog", {"paper_id": paper_id, "limit": limit})

    if raw["code"] != 200 or not raw.get("data"):
        return {"summary": "暂无消费记录", "records": [], "total_count": 0}

    busi_map = {1: "上机扣费", 2: "商品消费", 3: "套餐购买", 6: "充值", 7: "退款"}
    acct_map = {0: "现金", 1: "赠送", 2: "网费"}

    items = []
    for r in raw["data"]:
        t = datetime.fromtimestamp(r["create_time"]).strftime("%m-%d %H:%M") if r.get("create_time") else ""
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

    lines = [f"{i['time']} {i['type']} {i['amount']}元" for i in items[:10]]
    total = round(sum(abs(i["amount"]) for i in items), 2)

    return {
        "summary": f"最近{len(items)}笔记录：{'；'.join(lines)}。合计{total}元" if items else "暂无消费记录",
        "records": items,
        "total_count": len(items),
    }


@app.get("/api/package/{paper_id}", operation_id="package_query")
async def get_package(paper_id: str = "default", area_id: str = ""):
    """查询套餐。Dify Agent 调用，自动分→元 + 生成可读描述。"""
    body = {}
    if paper_id and paper_id != "default":
        body["paper_id"] = paper_id
        # 先查余额拿 area_id
        if not area_id:
            balance_raw = await call_fee_api("/queryBalance", {"paper_id": paper_id})
            if balance_raw["code"] == 200 and balance_raw.get("data", {}).get("status") == "0":
                area_id = balance_raw["data"].get("area_id", "")
    if area_id:
        body["area_id"] = area_id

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


@app.get("/health", operation_id="health")
async def health():
    """健康检查，同时验证 8 圈接口连通性"""
    result = {"status": "ok", "service": "billing-adapter", "fee_api_host": FEE_API_HOST}
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.post(f"{FEE_API_HOST}/queryBalance", json={"paper_id": "health_check"})
            result["fee_api"] = "connected" if resp.status_code in (200, 400) else f"HTTP {resp.status_code}"
    except Exception as e:
        result["status"] = "degraded"
        result["fee_api"] = str(e)
    return result
