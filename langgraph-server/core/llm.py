"""
MOOI v8 — LLM 统一接口
策略: 本地 Ollama 优先 → DeepSeek 云端兜底
所有节点/Agent 通过本模块获取 LLM 实例，无需关心底层切换逻辑
"""

from __future__ import annotations

import logging
import time as _time
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_ollama import ChatOllama

from core.config import (
    OLLAMA_BASE_URL,
    LLM_MODEL,
    LLM_TEMPERATURE,
    LLM_PRIMARY,
    LLM_REQUEST_TIMEOUT,
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_MODEL,
)
import core.circuit_breaker as cb

logger = logging.getLogger(__name__)


from contextvars import ContextVar
_last_provider: ContextVar[str] = ContextVar("last_provider", default="")


def get_last_provider() -> str:
    """返回本次 async 上下文中最近成功的 provider(ollama/deepseek)"""
    return _last_provider.get()


def _wrap_breaker(llm: Runnable, provider: str) -> Runnable:
    """用 with_listeners 把成功/失败回报到熔断器 + 记录实际服务 provider"""
    def _on_end(_run_obj):
        cb.record_success(provider)
        _last_provider.set(provider)

    def _on_error(_run_obj):
        cb.record_failure(provider)

    return llm.with_listeners(on_end=_on_end, on_error=_on_error)

# 缓存 Ollama 可用状态，避免每次都探测
_ollama_available: bool | None = None
_ollama_probe_ts: float = 0.0  # 上次探测时间戳
_OLLAMA_PROBE_TTL: float = 300.0  # 缓存有效期（秒）


async def _check_ollama() -> bool:
    """探测 Ollama 是否可用（带缓存，TTL 300s）"""
    global _ollama_available, _ollama_probe_ts
    now = _time.monotonic()
    if _ollama_available is not None and (now - _ollama_probe_ts) < _OLLAMA_PROBE_TTL:
        return _ollama_available
    # 缓存过期或首次探测，重新检查
    _ollama_available = None

    import httpx
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get(f"{OLLAMA_BASE_URL}/api/tags")
            if resp.status_code == 200:
                models = [m.get("name", "") for m in resp.json().get("models", [])]
                # 检查目标模型是否已拉取（模糊匹配，如 "qwen2.5:7b" 匹配 "qwen2.5:7b"）
                model_base = LLM_MODEL.split(":")[0]
                available = any(model_base in m for m in models)
                if available:
                    _ollama_available = True
                    _ollama_probe_ts = now
                    logger.info(f"✅ Ollama 可用，模型 {LLM_MODEL} 已就绪")
                else:
                    _ollama_available = False
                    _ollama_probe_ts = now
                    logger.warning(f"⚠️ Ollama 在线但模型 {LLM_MODEL} 不存在，可用模型: {models}")
                return _ollama_available
    except Exception as e:
        logger.warning(f"⚠️ Ollama 不可用: {e}")

    _ollama_available = False
    _ollama_probe_ts = now
    return False


async def _health_probe() -> str:
    """B16：Ollama → DeepSeek 健康探针。
    Ollama 可用 → 'ollama'；不可用且 DeepSeek 配置存在 → 'deepseek'（降级）。
    无 DeepSeek 配置时仍返回 'ollama'（保留试探路径，与 get_llm 一致）。"""
    if await _check_ollama():
        return "ollama"
    if DEEPSEEK_API_KEY:
        logger.warning("⚠️ Ollama 探针失败，降级 DeepSeek（B16）")
        return "deepseek"
    return "ollama"


def _get_deepseek_llm(
    temperature: float | None = None,
    json_mode: bool = False,
) -> BaseChatModel:
    """获取 DeepSeek 云端 LLM"""
    from langchain_openai import ChatOpenAI

    kwargs: dict[str, Any] = {
        "api_key": DEEPSEEK_API_KEY,
        "base_url": DEEPSEEK_BASE_URL,
        "model": DEEPSEEK_MODEL,
        "temperature": temperature if temperature is not None else LLM_TEMPERATURE,
        "timeout": LLM_REQUEST_TIMEOUT,
        "max_retries": 0,  # 交给熔断器 + with_fallbacks,不要 SDK 自己重试
    }
    if json_mode:
        kwargs["model_kwargs"] = {"response_format": {"type": "json_object"}}
    return ChatOpenAI(**kwargs)


def _get_ollama_llm(
    temperature: float | None = None,
    json_mode: bool = False,
) -> BaseChatModel:
    """获取本地 Ollama LLM"""
    kwargs: dict[str, Any] = {
        "base_url": OLLAMA_BASE_URL,
        "model": LLM_MODEL,
        "temperature": temperature if temperature is not None else LLM_TEMPERATURE,
        "keep_alive": "1h",  # 模型常驻内存，避免冷启动
        "client_kwargs": {"timeout": LLM_REQUEST_TIMEOUT},
    }
    if json_mode:
        kwargs["format"] = "json"
    return ChatOllama(**kwargs)


def _attach_tracing(llm: BaseChatModel) -> BaseChatModel:
    """挂 Langfuse callback;未启用则原样返回"""
    try:
        from core.tracing import get_lc_callbacks
        cbs = get_lc_callbacks()
        if cbs:
            return llm.with_config(callbacks=cbs)
    except Exception:
        pass
    return llm


async def get_llm(
    temperature: float | None = None,
    json_mode: bool = False,
    prefer: str | None = None,
) -> Runnable:
    """
    获取 LLM 实例。策略:
    - LLM_PRIMARY 控制主提供方(ollama | deepseek),默认 ollama
    - prefer 参数临时覆盖主级(router/分类等场景强制本地)
    - 主提供方调用失败 → with_fallbacks 自动切另一方
    - 熔断器记录连续失败 ≥3 次 → 跳过该 provider,30s 后半开试探
    - 两者都 unhealthy → 仍保留一次试探机会;试探失败抛异常,上层显示"系统繁忙"
    """
    ollama_llm = _wrap_breaker(
        _get_ollama_llm(temperature=temperature, json_mode=json_mode), "ollama"
    )
    deepseek_llm = (
        _wrap_breaker(
            _get_deepseek_llm(temperature=temperature, json_mode=json_mode), "deepseek"
        ) if DEEPSEEK_API_KEY else None
    )

    # 决定主级(prefer > LLM_PRIMARY)
    primary_name = (prefer or LLM_PRIMARY or "ollama").lower()

    # 熔断器过滤:unhealthy provider 后置
    providers: list[tuple[str, Runnable]] = []
    if primary_name == "deepseek" and deepseek_llm is not None:
        providers.append(("deepseek", deepseek_llm))
        providers.append(("ollama", ollama_llm))
    else:
        providers.append(("ollama", ollama_llm))
        if deepseek_llm is not None:
            providers.append(("deepseek", deepseek_llm))

    healthy = [(n, l) for n, l in providers if cb.is_available(n)]
    unhealthy = [(n, l) for n, l in providers if not cb.is_available(n)]
    ordered = healthy + unhealthy  # 全部熔断时仍保留试探路径
    if unhealthy:
        logger.info(f"🔌 provider 重排: healthy={[n for n,_ in healthy]} unhealthy={[n for n,_ in unhealthy]}")

    if not ordered:
        logger.warning("⚠️ 无可用 LLM provider,强制使用 Ollama")
        chain: Runnable = ollama_llm
    elif len(ordered) == 1:
        chain = ordered[0][1]
    else:
        chain = ordered[0][1].with_fallbacks([l for _, l in ordered[1:]])

    return _attach_tracing(chain)


def reset_ollama_cache():
    """重置 Ollama 可用性缓存（用于运行时 Ollama 恢复后重新探测）"""
    global _ollama_available, _ollama_probe_ts
    _ollama_available = None
    _ollama_probe_ts = 0.0
