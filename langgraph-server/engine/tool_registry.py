"""
工具注册表 — 核心框架
借鉴 Claude Code: 统一 Tool 接口 + 工厂注册 + 生命周期管理
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable, TypeVar

# 工具处理函数类型变量：装饰器原样返回 fn，保持签名不变（消 untyped-decorator）
_ToolFn = TypeVar("_ToolFn", bound=Callable[..., Awaitable[dict[str, Any]]])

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
    intent_categories: list[str] = field(default_factory=list)  # F5：意图白名单，空=不约束意图路径
    system_only: bool = False  # P2-1：诊断/系统直达专用工具，禁止 LLM intent 路径直调


# ── 重试 backoff 参数 ─────────────────────────────────────
RETRY_BACKOFF_BASE = 0.3   # 秒
RETRY_BACKOFF_MAX = 3.0    # Retry-After 上限（防恶意 header 卡死 agent）


# ── 注册表 ───────────────────────────────────────────────

TOOL_REGISTRY: dict[str, ToolDef] = {}

# ── F5：系统调用白名单（app 隔离）─────────────────────────
# execute_tool 不带 intent 的调用（fast_path 等系统直达路径）必须命中
# SYSTEM_TOOL_ALLOWLIST[app] 才放行；不同 app 互不影响。
SYSTEM_TOOL_ALLOWLIST: dict[str, set[str]] = {}

# F5：仅对显式启用强制的 app 生效；其余 app（如 moii）原样放行，
# 避免运行时强制误伤未注册 intent / 未注册 allowlist 的既有调用方。
_ENFORCED_APPS: set[str] = {"bot8p"}


def register_system_caller(app: str, tool_name: str) -> None:
    """登记某 app 的系统直达工具（绕过 intent 校验的合法路径）。"""
    SYSTEM_TOOL_ALLOWLIST.setdefault(app, set()).add(tool_name)


def assert_allowlist_ready(app: str, required: set[str]) -> None:
    """启动期断言：required 必须全部已 register_system_caller，否则启动失败。"""
    got = SYSTEM_TOOL_ALLOWLIST.get(app, set())
    missing = required - got
    assert not missing, f"SYSTEM_TOOL_ALLOWLIST[{app}] missing: {missing}"


def assert_intent_coverage(domains: set[str]) -> None:
    """启动期断言（P2-2）：给定 domain 下所有已注册工具，必须显式声明
    intent_categories 或标记 system_only，否则启动失败。

    Why: bot8p 强制模式下，intent 路径对「空 intent_categories」是放行的。若新增
    工具漏配分类，会在 LLM 路径默认全放行，绕过准入。把它拦在启动期而非运行期，
    让漏配在部署时立刻暴露。
    """
    missing = sorted(
        name for name, t in TOOL_REGISTRY.items()
        if t.domain in domains and not t.system_only and not t.intent_categories
    )
    assert not missing, (
        f"以下 bot8p 工具缺 intent_categories（或须标记 system_only）: {missing}"
    )


# 服务端注入字段：执行前 strip，禁止 LLM/调用方覆盖（store_id 走 ContextVar）
_INJECTED_FIELDS = {"store_id", "site_id"}


def _strip_server_fields(args: dict) -> dict:
    return {k: v for k, v in args.items() if k not in _INJECTED_FIELDS}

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
    intent_categories: list[str] | None = None,
    system_only: bool = False,
) -> Callable[[_ToolFn], _ToolFn]:
    """
    工具注册装饰器。用法：
    @register_tool("billing.balance", required_args=["paper_id"])
    async def balance_query(args, client):
        ...
    """
    def decorator(fn: _ToolFn) -> _ToolFn:
        domain = name.split(".")[0] if "." in name else ""
        tool = ToolDef(
            name=name,
            description=description or fn.__doc__ or "",
            required_args=required_args or [],
            optional_args=optional_args or [],
            handler=fn,
            retries=retries,
            domain=domain,
            intent_categories=intent_categories or [],
            system_only=system_only,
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
async def execute_tool(
    tool_name: str, args: dict, *, intent: str | None = None, app: str | None = None,
    system_caller: bool = False,
) -> dict:
    """
    统一工具执行入口。生命周期：
    0. F5 运行时准入校验（仅 enforced app，按调用方类型隔离）
    1. 查找工具
    2. 验证必填参数
    3. 带重试执行
    4. 结构化错误处理 + 日志

    intent / app / system_caller 为 kw-only，准入校验仅对 _ENFORCED_APPS（bot8p）生效：
    - system_caller=True → 系统直达路径（fast_path 等），须命中 SYSTEM_TOOL_ALLOWLIST[app]；
    - 否则 intent=<str> → LLM/router 路径，按工具 intent_categories 校验；
      system_only 工具禁止 LLM intent 直调。
    - 否则（intent=None 且非 system_caller）→ legacy/internal 调用，放行（不强制）。
    用显式 system_caller 区分「系统直达」与「legacy/内部」，不再用 intent is None 推断，
    避免在 APP=bot8p 环境下误拦既有未传 intent 的普通工具调用。
    app=None 时回退到环境变量 APP。
    """
    tool = TOOL_REGISTRY.get(tool_name)
    if not tool:
        return {"success": False, "error": f"未知工具: {tool_name}"}

    # ── F5 运行时准入校验（仅 enforced app）──
    if app is None:
        app = os.environ.get("APP", "")
    if app in _ENFORCED_APPS:
        if system_caller:
            # 系统直达路径：须命中 allowlist
            if tool_name not in SYSTEM_TOOL_ALLOWLIST.get(app, set()):
                return {"success": False, "error": "system_tool_not_in_allowlist"}
        elif intent is not None:
            # LLM/router 路径：诊断类 system_only 工具禁止直调；
            # 其余按 intent_categories 白名单校验（漏配工具由 lifespan assert 拦在启动期）
            if tool.system_only:
                return {"success": False, "error": "tool_is_system_only"}
            if tool.intent_categories and intent not in tool.intent_categories:
                return {"success": False, "error": "tool_intent_mismatch"}
        # else: intent=None 且非 system_caller → legacy/internal 调用，放行（不强制）

        # 服务端注入字段执行前剥离（store_id 由 ContextVar 注入；防 LLM/调用方覆盖）。
        # 仅 enforced app（bot8p 防注入路径）剥离，其余 app 原样透传，
        # 不影响未启用 guard 的 app 或确需显式 site_id/store_id 的内部工具。
        args = _strip_server_fields(args)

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
