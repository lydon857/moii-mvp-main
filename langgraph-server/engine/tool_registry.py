"""
工具注册表 — 核心框架
借鉴 Claude Code: 统一 Tool 接口 + 工厂注册 + 生命周期管理
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

import httpx

from core.config import EXECUTOR_TIMEOUT
from core.cost_tracker import track_tool_call

logger = logging.getLogger(__name__)

# ── HTTP 客户端（全局复用） ─────────────────────────────
_client: httpx.AsyncClient | None = None


async def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        from core.request_id import _httpx_inject_rid
        _client = httpx.AsyncClient(
            timeout=EXECUTOR_TIMEOUT,
            event_hooks={"request": [_httpx_inject_rid]},
        )
    return _client


async def close_client():
    global _client
    if _client and not _client.is_closed:
        await _client.aclose()
        _client = None


# ── 错误类型（借鉴 Claude Code 结构化错误） ──────────────

class ToolError(Exception):
    """工具执行错误基类"""
    def __init__(self, message: str, tool_name: str = "", retryable: bool = False):
        super().__init__(message)
        self.tool_name = tool_name
        self.retryable = retryable


class UpstreamError(ToolError):
    """上游 API 错误（5xx / 429 / 超时 / 连接失败），可重试。

    status_code / retry_after：由 HTTP helper 注入，registry 层据此决定 backoff。
    """
    def __init__(
        self,
        message: str,
        tool_name: str = "",
        status_code: int | None = None,
        retry_after: float | None = None,
    ):
        super().__init__(message, tool_name=tool_name, retryable=True)
        self.status_code = status_code
        self.retry_after = retry_after


class BusinessError(ToolError):
    """业务限制（用户不在线），不重试，需向用户解释"""
    def __init__(self, message: str, tool_name: str = "", status_code: int | None = None):
        super().__init__(message, tool_name=tool_name, retryable=False)
        self.status_code = status_code


# ── 工具定义 ─────────────────────────────────────────────

@dataclass
class ToolDef:
    """工具定义（对标 Claude Code 的 Tool<I,O,P>）"""
    name: str
    description: str
    required_args: list[str]
    optional_args: list[str] = field(default_factory=list)
    handler: Callable[..., Awaitable[dict]] = None  # async (args, client) -> dict
    retries: int = 1  # 失败重试次数（副作用 POST 必须显式置 0）
    domain: str = ""  # billing / fault / food / game / rag / memory / user


# ── 重试 backoff 参数 ─────────────────────────────────────
RETRY_BACKOFF_BASE = 0.3   # 秒
RETRY_BACKOFF_MAX = 3.0    # Retry-After 上限（防恶意 header 卡死 agent）


# ── 注册表 ───────────────────────────────────────────────

TOOL_REGISTRY: dict[str, ToolDef] = {}

# ── 工具结果缓存（幂等工具，TTL 10 秒）──────────────────
IDEMPOTENT_TOOLS = {
    "billing.balance", "billing.package", "billing.consume", "user.info",
    "food.categories", "food.list", "food.stock",
    "food.order_list", "food.order_detail", "food.calc_price",
}
_tool_cache: dict[str, tuple[float, dict]] = {}  # key → (expire_time, result)
# 反向索引：tool_name → set of cache keys，便于按工具名定向失效
# Why: cache key 是 md5(tool_name:args)，无法反查；写操作（如 create_order）之后
# 需要清掉相关幂等工具（order_list/order_detail）的旧缓存，否则用户刚下完单查列表
# 仍是旧数据。
_cache_tool_index: dict[str, set[str]] = {}
CACHE_TTL = 10  # 秒（默认）
# 不常变的数据缓存更久
_LONG_CACHE_TOOLS = {"food.categories", "food.list", "user.info"}
CACHE_TTL_LONG = 300  # 5 分钟


def _cache_key(tool_name: str, args: dict) -> str:
    raw = f"{tool_name}:{json.dumps(args, sort_keys=True, default=str)}"
    return hashlib.md5(raw.encode()).hexdigest()


def _get_cached(key: str) -> dict | None:
    if key in _tool_cache:
        expire, result = _tool_cache[key]
        if time.monotonic() < expire:
            return result
        del _tool_cache[key]
    return None


def _set_cache(key: str, result: dict, ttl: float = CACHE_TTL, tool_name: str = ""):
    # 限制缓存大小
    if len(_tool_cache) > 500:
        # 清理过期条目
        now = time.monotonic()
        expired = [k for k, (exp, _) in _tool_cache.items() if now >= exp]
        for k in expired:
            del _tool_cache[k]
            # 同步从反向索引删
            for keys in _cache_tool_index.values():
                keys.discard(k)
    _tool_cache[key] = (time.monotonic() + ttl, result)
    if tool_name:
        _cache_tool_index.setdefault(tool_name, set()).add(key)


def invalidate_tool_cache(*tool_names: str) -> int:
    """清掉指定幂等工具的所有缓存条目（不限 args），返回清理数。

    调用方：写操作成功后（例如 food.create_order 成功 → 清掉
    food.order_list / food.order_detail 的缓存）。
    """
    removed = 0
    for name in tool_names:
        keys = _cache_tool_index.pop(name, set())
        for k in keys:
            if _tool_cache.pop(k, None) is not None:
                removed += 1
    return removed


def _get_ttl(tool_name: str) -> float:
    return CACHE_TTL_LONG if tool_name in _LONG_CACHE_TOOLS else CACHE_TTL


def register_tool(
    name: str,
    description: str = "",
    required_args: list[str] | None = None,
    optional_args: list[str] | None = None,
    retries: int = 1,
):
    """
    工具注册装饰器。用法：
    @register_tool("billing.balance", required_args=["paper_id"])
    async def balance_query(args, client):
        ...
    """
    def decorator(fn: Callable[..., Awaitable[dict]]):
        domain = name.split(".")[0] if "." in name else ""
        tool = ToolDef(
            name=name,
            description=description or fn.__doc__ or "",
            required_args=required_args or [],
            optional_args=optional_args or [],
            handler=fn,
            retries=retries,
            domain=domain,
        )
        TOOL_REGISTRY[name] = tool
        return fn
    return decorator


def get_tool(name: str) -> ToolDef | None:
    return TOOL_REGISTRY.get(name)


def list_tools() -> dict[str, dict]:
    """返回旧格式的工具列表，兼容现有 agent prompt"""
    result = {}
    for name, tool in TOOL_REGISTRY.items():
        result[name] = {
            "description": tool.description,
            "required_args": tool.required_args,
            "optional_args": tool.optional_args,
        }
    return result


# ── 统一执行器（验证 → 重试 → 执行 → 错误处理） ────────
from core.tracing import observe as _observe


@_observe(name="tool:execute")
async def execute_tool(tool_name: str, args: dict) -> dict:
    """
    统一工具执行入口。生命周期：
    1. 查找工具
    2. 验证必填参数
    3. 带重试执行
    4. 结构化错误处理 + 日志
    """
    tool = TOOL_REGISTRY.get(tool_name)
    if not tool:
        return {"success": False, "error": f"未知工具: {tool_name}"}

    # ── 参数验证 ──
    # 注意：用 None / "" 判定"缺失"，不能用 `not args.get(k)`，
    #      否则数值 0（如 category_id=0 表"全部"）会被误判为缺失。
    logger.info(f"工具 {tool_name} 调用参数: {args}")
    missing = [
        k for k in tool.required_args
        if args.get(k) is None or args.get(k) == ""
    ]
    if missing:
        return {"success": False, "error": f"缺少必填参数: {missing}"}

    # ── 缓存命中检查（幂等工具） ──
    cache_hit_key = None
    if tool_name in IDEMPOTENT_TOOLS:
        cache_hit_key = _cache_key(tool_name, args)
        cached = _get_cached(cache_hit_key)
        if cached is not None:
            logger.debug(f"工具 {tool_name} 缓存命中")
            track_tool_call(tool_name=tool_name, duration_ms=0, success=True, cached=True)
            return cached

    # ── 带重试执行 ──
    client = await get_client()
    last_error: Exception | None = None

    import asyncio as _asyncio

    for attempt in range(tool.retries + 1):
        start = time.monotonic()
        try:
            result = await tool.handler(args, client)
            elapsed = time.monotonic() - start
            elapsed_ms = int(elapsed * 1000)
            logger.debug(f"工具 {tool_name} 执行成功 ({elapsed:.1f}s)")
            track_tool_call(tool_name=tool_name, duration_ms=elapsed_ms, success=True, cached=False)
            ret = {"success": True, "data": result}
            if cache_hit_key:
                _set_cache(cache_hit_key, ret, _get_ttl(tool_name), tool_name=tool_name)
            return ret

        except BusinessError as e:
            # 4xx / 参数校验类：不重试，直接返回
            elapsed = time.monotonic() - start
            logger.info(f"工具 {tool_name} 业务限制 ({elapsed:.1f}s): {e}")
            return {"success": False, "error": str(e)}

        except UpstreamError as e:
            last_error = e
            elapsed = time.monotonic() - start
            if attempt < tool.retries:
                backoff = _compute_backoff(attempt, getattr(e, "retry_after", None))
                logger.warning(
                    f"工具 {tool_name} 上游错误 (attempt {attempt+1}/{tool.retries+1}): "
                    f"{e} — {backoff:.2f}s 后重试"
                )
                await _asyncio.sleep(backoff)
                continue
            logger.error(f"工具 {tool_name} 上游错误，重试耗尽 ({elapsed:.1f}s): {e}")

        except httpx.TimeoutException as e:
            # 兜底：handler 没经过 http_helper 时仍然触发这里
            last_error = e
            if attempt < tool.retries:
                backoff = _compute_backoff(attempt, None)
                logger.warning(
                    f"工具 {tool_name} 超时 (attempt {attempt+1}/{tool.retries+1}) — "
                    f"{backoff:.2f}s 后重试"
                )
                await _asyncio.sleep(backoff)
                continue
            logger.error(f"工具 {tool_name} 超时，重试耗尽")

        except httpx.HTTPStatusError as e:
            # handler 直接 raise_for_status 的兜底路径：按 5xx/429 重试，4xx 放弃
            last_error = e
            status = e.response.status_code
            elapsed = time.monotonic() - start
            is_retryable = status >= 500 or status == 429
            if is_retryable and attempt < tool.retries:
                ra = _parse_response_retry_after(e.response)
                backoff = _compute_backoff(attempt, ra)
                logger.warning(
                    f"工具 {tool_name} HTTP {status} (attempt {attempt+1}/{tool.retries+1}) — "
                    f"{backoff:.2f}s 后重试"
                )
                await _asyncio.sleep(backoff)
                continue
            logger.error(f"工具 {tool_name} HTTP {status} ({elapsed:.1f}s)")
            if not is_retryable:
                # 4xx：不重试、直接返回业务错误
                return {"success": False, "error": f"上游 HTTP {status}"}

        except Exception as e:
            elapsed = time.monotonic() - start
            logger.error(f"工具 {tool_name} 异常 ({elapsed:.1f}s): {type(e).__name__}: {e}")
            return {"success": False, "error": "工具执行异常，请稍后重试"}

    return {"success": False, "error": f"上游不可用: {last_error}"}


def _compute_backoff(attempt: int, retry_after: float | None) -> float:
    """指数 backoff：0.3s → 0.6s → 1.2s...；如上游给了 Retry-After 且更大则用它（上限保护）。"""
    exp = RETRY_BACKOFF_BASE * (2 ** attempt)
    if retry_after is not None:
        return min(max(exp, retry_after), RETRY_BACKOFF_MAX)
    return min(exp, RETRY_BACKOFF_MAX)


def _parse_response_retry_after(resp) -> float | None:
    try:
        value = resp.headers.get("Retry-After")
    except Exception:
        return None
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return None
