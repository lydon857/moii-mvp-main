"""[F1] 上游 HTTP 统一分诊 helper — 跨 app 共享层。

原路径 `apps/moii/tools/http_helper.py`，因 bot8p 也用同函数（5-vip 根因 1
"bot8p 跑 moii 的实现"），M1 PR2b 把它提升到 `core/`。

所有工具调 mock-api-* 时走 request_upstream，把 HTTP 异常翻译成：

- 5xx / 429 / 超时 / 连接失败 → UpstreamError（registry 会重试 + backoff）
- 4xx                        → BusinessError（registry 不重试，直接回给 agent）
- 非 JSON body              → UpstreamError（上游协议损坏）

429 的 Retry-After header 会以秒数（float）透传到 UpstreamError，registry
决定 backoff 时优先尊重该值。
"""

from __future__ import annotations

import json as _json

import httpx

from engine.tool_registry import BusinessError, UpstreamError


def _parse_retry_after(value: str | None) -> float | None:
    """RFC 7231 Retry-After：秒数 或 HTTP-date。只处理秒数。"""
    if not value:
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, seconds)


async def request_upstream(
    client: httpx.AsyncClient,
    method: str,
    base_url: str,
    path: str,
    **kwargs,
) -> dict:
    """发起上游请求并做分诊。返回解析后的 JSON dict。"""
    url = f"{base_url}{path}"
    try:
        resp = await client.request(method, url, **kwargs)
    except httpx.TimeoutException as e:
        raise UpstreamError(f"{path} 超时", tool_name=path) from e
    except httpx.RequestError as e:
        # 连接拒绝 / DNS / 网络类错误
        raise UpstreamError(f"{path} 连接失败: {e}", tool_name=path) from e

    status = resp.status_code
    if status == 429:
        retry_after = _parse_retry_after(resp.headers.get("Retry-After"))
        raise UpstreamError(
            f"{path} HTTP 429 限流",
            tool_name=path,
            status_code=429,
            retry_after=retry_after,
        )
    if status >= 500:
        raise UpstreamError(
            f"{path} HTTP {status}",
            tool_name=path,
            status_code=status,
        )
    if status >= 400:
        snippet = (resp.text or "")[:200]
        raise BusinessError(f"{path} HTTP {status}: {snippet}", tool_name=path, status_code=status)

    try:
        return resp.json()
    except (_json.JSONDecodeError, ValueError) as e:
        raise UpstreamError(
            f"{path} 返回非 JSON: {(resp.text or '')[:80]}",
            tool_name=path,
            status_code=status,
        ) from e
