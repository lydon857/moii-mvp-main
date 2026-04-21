"""
8圈计费 Adapter — 代理真实 8 圈 HTTP API，对 Agent 暴露友好接口
真实 8 圈接口文档：knowledge-base/api/FEE_HTTP_API.md

架构：Agent → POST /api/balance → Adapter → POST /queryBalance → 8圈(4544)
      Adapter 负责：分→元转换 + 生成自然语言 summary + 错误兜底

布局：
- main.py      — routes + lifespan（你在看）
- constants.py — busi_type / account_type 映射
- services.py  — 分→元、summary 拼接、原始响应归一

环境变量：
  FEE_API_HOST: 8 圈计费服务地址（从 .env 配置）
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel, Field

from core.app_factory import create_app
from core.health import add_health_endpoint
from core.http import call_upstream, close_client

from . import services

FEE_API_HOST = os.getenv("FEE_API_HOST", "")

logger = logging.getLogger("billing")


async def call_fee_api(path: str, body: dict) -> dict:
    return await call_upstream(FEE_API_HOST, path, body, retries=2, error_code=502)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_client()


app = create_app(
    title="8圈计费系统 Adapter",
    description="代理真实8圈计费接口，对Agent暴露友好格式（分→元 + summary）",
    version="v4.0.0",
    lifespan=lifespan,
)
add_health_endpoint(
    app, service="billing-adapter",
    upstream_url=FEE_API_HOST, upstream_path="/queryBalance",
)


class BalanceRequest(BaseModel):
    paper_id: str = Field(description="会员ID")


class ConsumeRequest(BaseModel):
    paper_id: str = Field(description="会员ID")
    limit: int = Field(default=20, description="查询条数，默认20")


class PackageRequest(BaseModel):
    paper_id: str = Field(default="", description="会员ID，用于确定会员等级")
    area_id: str = Field(default="", description="区域ID，用于筛选套餐")


# ── Agent 友好接口 ────────────────────────────────────────

@app.post("/api/balance", operation_id="balance_query")
async def query_balance(req: BalanceRequest):
    """查询余额。Agent 调用，自动分→元 + 生成 summary。"""
    raw = await call_fee_api("/queryBalance", {"paper_id": req.paper_id})
    if raw["code"] != 200 or not raw.get("data") or raw["data"].get("status") != "0":
        logger.warning(
            "[balance] 8圈异常: paper_id=%s code=%s msg=%s data=%s",
            req.paper_id, raw.get("code"), raw.get("msg"), raw.get("data"),
        )
    return services.build_balance_summary(raw, req.paper_id)


@app.post("/api/consume", operation_id="consume_query")
async def query_consume(req: ConsumeRequest):
    """查询消费流水。Agent 调用，自动分→元 + 时间戳→可读时间。"""
    raw = await call_fee_api(
        "/queryConsumeLog", {"paper_id": req.paper_id, "limit": req.limit}
    )
    # 兜底：8圈接口在某些 limit 值下会返回空，用默认值重试
    if raw["code"] == 200 and not raw.get("data") and req.limit != 50:
        raw = await call_fee_api("/queryConsumeLog", {"paper_id": req.paper_id})
    return services.build_consume_summary(raw)


@app.post("/api/package", operation_id="package_query")
async def query_package(req: PackageRequest):
    """查询套餐。Agent 调用，自动分→元 + 生成可读描述。"""
    body: dict = {}
    if req.paper_id and req.paper_id != "default":
        body["paper_id"] = req.paper_id
        if not req.area_id:
            balance_raw = await call_fee_api(
                "/queryBalance", {"paper_id": req.paper_id}
            )
            if balance_raw["code"] == 200 and balance_raw.get("data", {}).get("status") == "0":
                body["area_id"] = balance_raw["data"].get("area_id", "")
    if req.area_id:
        body["area_id"] = req.area_id

    raw = await call_fee_api("/queryPackageList", body)
    return services.build_package_summary(raw)


# ── 8 圈原始接口透传（供调试/其他服务直接调用）────────

@app.post("/queryBalance", operation_id="raw_balance")
async def proxy_query_balance(body: dict):
    return await call_fee_api("/queryBalance", body)


@app.post("/queryConsumeLog", operation_id="raw_consume")
async def proxy_query_consume_log(body: dict):
    return await call_fee_api("/queryConsumeLog", body)


@app.post("/queryPackageList", operation_id="raw_package")
async def proxy_query_package_list(body: dict):
    return await call_fee_api("/queryPackageList", body)
