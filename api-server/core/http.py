"""共享 httpx 客户端 — 单例 AsyncClient + 通用上游调用"""
from __future__ import annotations

import logging

import httpx

from core.request_id import httpx_inject_rid

logger = logging.getLogger(__name__)

_client: httpx.AsyncClient | None = None


async def get_client() -> httpx.AsyncClient:
    """获取全局 httpx 单例，自动注入 request-id。"""
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=10,
            event_hooks={"request": [httpx_inject_rid]},
        )
    return _client


async def close_client() -> None:
    """关闭全局 httpx 客户端，在 lifespan shutdown 时调用。"""
    global _client
    if _client and not _client.is_closed:
        await _client.aclose()
        _client = None


async def call_upstream(
    base_url: str,
    path: str,
    body: dict,
    *,
    retries: int = 2,
    error_code: int = 502,
) -> dict:
    """调用上游 HTTP 接口，复用连接池，偶发 400 自动重试。

    Args:
        base_url: 上游服务地址（如 FEE_API_HOST）
        path: 接口路径（如 /queryBalance）
        body: POST body
        retries: 最大重试次数
        error_code: adapter 自身故障时返回的 HTTP code
    """
    client = await get_client()
    for attempt in range(retries):
        try:
            resp = await client.post(f"{base_url}{path}", json=body)
            data = resp.json()
            if data.get("code") == 400 and attempt < retries - 1:
                continue
            return data
        except httpx.ConnectError:
            if attempt < retries - 1:
                continue
            logger.exception("call_upstream 连接失败 base=%s path=%s", base_url, path)
            return {"code": error_code, "msg": f"上游服务连接失败({base_url})", "data": None}
        except httpx.TimeoutException:
            logger.exception("call_upstream 超时 base=%s path=%s", base_url, path)
            return {"code": error_code, "msg": "上游服务响应超时", "data": None}
        except Exception:
            # 裸 catch 不吞 stacktrace，线上可诊断
            logger.exception("call_upstream 未分类异常 base=%s path=%s", base_url, path)
            return {"code": error_code, "msg": "上游服务连接失败", "data": None}
    return {"code": error_code, "msg": "重试耗尽", "data": None}
