"""
8圈用户信息 Adapter — 代理真实 8 圈 queryClientUser 接口
真实 8 圈接口文档：knowledge-base/api/FEE_HTTP_API.md (接口4)

架构：LangGraph Agent → GET /api/client-user/{client_id} → Adapter → POST /queryClientUser → 8圈(4544)
      Adapter 负责：字段友好化 + 年龄/性别可读 + 生成自然语言 summary + 错误兜底

布局：
- main.py      — routes + lifespan（你在看）
- constants.py — gender/level/status 映射
- services.py  — 响应拼装 build_client_user_summary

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

from .services import build_client_user_summary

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
    return build_client_user_summary(raw, client_id)


# ── 8 圈原始接口透传（供调试）─────────────────────────

@app.post("/queryClientUser", operation_id="raw_query_client_user")
async def proxy_query_client_user(body: dict):
    return await call_fee_api("/queryClientUser", body)
