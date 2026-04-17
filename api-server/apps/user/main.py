"""
8圈用户信息 Adapter — 代理真实 8 圈 queryClientUser 接口
真实 8 圈接口文档：knowledge-base/api/FEE_HTTP_API.md (接口4)

架构：LangGraph Agent → GET /api/client-user/{client_id} → Adapter → POST /queryClientUser → 8圈(4544)
      Adapter 负责：字段友好化 + 年龄/性别可读 + 生成自然语言 summary + 错误兜底

环境变量：
  FEE_API_HOST: 8 圈计费服务地址（从 .env 配置）
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from core.app_factory import create_app
from core.health import add_health_endpoint
from core.http import call_upstream, close_client

# ── 配置 ──────────────────────────────────────────────
FEE_API_HOST = os.getenv("FEE_API_HOST", "")


async def call_fee_api(path: str, body: dict) -> dict:
    return await call_upstream(FEE_API_HOST, path, body, retries=3, error_code=502)


# ── Lifespan ──────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_client()


# ── App ───────────────────────────────────────────────
app = create_app(
    title="8圈用户信息 Adapter",
    description="代理真实8圈 queryClientUser 接口，对 LangGraph Agent 暴露友好格式",
    version="v1.0.0",
    lifespan=lifespan,
)
add_health_endpoint(
    app,
    service="user-adapter",
    upstream_url=FEE_API_HOST,
    upstream_path="/queryClientUser",
)


# ── 映射常量 ─────────────────────────────────────────

GENDER_MAP = {0: "女", 1: "男"}
LEVEL_MAP = {0: "临时卡", 1: "普通会员", 2: "银卡会员", 3: "金卡会员", 4: "钻石会员"}
STATUS_MAP = {0: "激活", 1: "上机中", 2: "挂机中"}


# ── Agent 友好接口 ────────────────────────────────────

@app.get("/api/client-user/{client_id}", operation_id="query_client_user")
async def get_client_user(client_id: str):
    """
    根据客户机ID查询当前上机用户信息。
    LangGraph Agent 调用，自动生成 summary + 字段友好化。
    """
    raw = await call_fee_api("/queryClientUser", {"client_id": client_id})

    if raw["code"] != 200 or not raw.get("data"):
        msg = raw.get("msg", "查询失败")
        return {
            "summary": f"客户机 {client_id} 查询失败：{msg}",
            "client_id": client_id,
            "online": False,
        }

    d = raw["data"]
    gender = GENDER_MAP.get(d.get("is_male"), "未知")
    level = LEVEL_MAP.get(d.get("account_level", 0), f"等级{d.get('account_level')}")
    status = STATUS_MAP.get(d.get("online_status"), "未知")
    name = d.get("real_name", "未知")
    age = d.get("age", 0)
    area = d.get("area_name", "")

    summary_parts = [f"{name}（{gender}，{age}岁）"]
    summary_parts.append(f"{level}")
    summary_parts.append(f"在{area}" if area else "")
    summary_parts.append(f"状态：{status}")

    return {
        "summary": "，".join(p for p in summary_parts if p),
        "client_id": client_id,
        "client_name": d.get("client_name", client_id),
        "online": True,
        "paper_id": d.get("paper_id", ""),
        "real_name": name,
        "gender": gender,
        "age": age,
        "birthday": d.get("birthday", ""),
        "account_level": d.get("account_level", 0),
        "level_name": level,
        "area_name": area,
        "online_status": d.get("online_status"),
        "status_name": status,
    }


# ── 8 圈原始接口透传（供调试）─────────────────────────

@app.post("/queryClientUser", operation_id="raw_query_client_user")
async def proxy_query_client_user(body: dict):
    """透传 8 圈 queryClientUser 原始接口"""
    return await call_fee_api("/queryClientUser", body)
