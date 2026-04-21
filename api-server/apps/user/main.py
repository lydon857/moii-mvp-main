"""
8圈用户信息 Adapter — 代理真实 8 圈 queryClientUser 接口
真实 8 圈接口文档：knowledge-base/api/FEE_HTTP_API.md (接口4)

架构：LangGraph Agent → GET /api/client-user/{client_id} → Adapter → POST /queryClientUser → 8圈(4544)
      Adapter 负责：字段友好化 + 年龄/性别可读 + 生成自然语言 summary + 错误兜底

环境变量：
  FEE_API_HOST: 8 圈计费服务地址（从 .env 配置）
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from core.app_factory import create_app
from core.health import add_health_endpoint
from core.http import call_upstream, close_client

from .constants import GENDER_CN, LEVEL_CN, ONLINE_STATUS_CN

FEE_API_HOST = os.getenv("FEE_API_HOST", "")


async def call_fee_api(path: str, body: dict) -> dict:
    return await call_upstream(FEE_API_HOST, path, body, retries=3, error_code=502)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_client()


app = create_app(
    title="8圈用户信息 Adapter",
    description="代理真实8圈 queryClientUser 接口，对 LangGraph Agent 暴露友好格式",
    version="v1.0.0",
    lifespan=lifespan,
)
add_health_endpoint(
    app, service="user-adapter",
    upstream_url=FEE_API_HOST, upstream_path="/queryClientUser",
)


# ── Agent 友好接口 ────────────────────────────────────

@app.get("/api/client-user/{client_id}", operation_id="query_client_user")
async def get_client_user(client_id: str):
    """根据客户机 ID 查询当前上机用户信息。"""
    raw = await call_fee_api("/queryClientUser", {"client_id": client_id})

    if raw["code"] != 200 or not raw.get("data"):
        msg = raw.get("msg", "查询失败")
        return {
            "summary": f"客户机 {client_id} 查询失败：{msg}",
            "client_id": client_id,
            "online": False,
        }

    d = raw["data"]
    gender = GENDER_CN.get(d.get("is_male"), "未知")
    level = LEVEL_CN.get(d.get("account_level", 0), f"等级{d.get('account_level')}")
    status = ONLINE_STATUS_CN.get(d.get("online_status"), "未知")
    name = d.get("real_name", "未知")
    age = d.get("age", 0)
    area = d.get("area_name", "")

    summary_parts = [f"{name}（{gender}，{age}岁）", level]
    if area:
        summary_parts.append(f"在{area}")
    summary_parts.append(f"状态：{status}")

    return {
        "summary": "，".join(summary_parts),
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
    return await call_fee_api("/queryClientUser", body)
