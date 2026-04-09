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
from langchain_ollama import ChatOllama

from config import (
    OLLAMA_BASE_URL,
    LLM_MODEL,
    LLM_TEMPERATURE,
    LLM_PRIMARY,
    DEEPSEEK_API_KEY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_MODEL,
)

logger = logging.getLogger(__name__)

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
    }
    if json_mode:
        kwargs["format"] = "json"
    return ChatOllama(**kwargs)


def _attach_tracing(llm: BaseChatModel) -> BaseChatModel:
    """挂 Langfuse callback;未启用则原样返回"""
    try:
        from tracing import get_lc_callbacks
        cbs = get_lc_callbacks()
        if cbs:
            return llm.with_config(callbacks=cbs)
    except Exception:
        pass
    return llm


async def get_llm(
    temperature: float | None = None,
    json_mode: bool = False,
) -> BaseChatModel:
    """
    获取 LLM 实例。策略:
    - LLM_PRIMARY 控制主提供方(ollama | deepseek),默认 ollama
    - 主提供方调用失败 → 自动 fallback 到另一方
    - 两者都失败 → 抛异常,上层显示"系统繁忙"提示
    使用 langchain 原生 with_fallbacks,任何 Exception 都会触发切换
    """
    ollama_llm = _get_ollama_llm(temperature=temperature, json_mode=json_mode)
    deepseek_llm = (
        _get_deepseek_llm(temperature=temperature, json_mode=json_mode)
        if DEEPSEEK_API_KEY else None
    )

    if LLM_PRIMARY == "deepseek" and deepseek_llm is not None:
        chain = deepseek_llm.with_fallbacks([ollama_llm])
    elif deepseek_llm is not None:
        chain = ollama_llm.with_fallbacks([deepseek_llm])
    else:
        if LLM_PRIMARY == "deepseek":
            logger.warning("⚠️ LLM_PRIMARY=deepseek 但 DEEPSEEK_API_KEY 未配置,降级到 Ollama")
        else:
            logger.warning("⚠️ DEEPSEEK_API_KEY 未配置,无云端兜底")
        chain = ollama_llm
    return _attach_tracing(chain)


def reset_ollama_cache():
    """重置 Ollama 可用性缓存（用于运行时 Ollama 恢复后重新探测）"""
    global _ollama_available, _ollama_probe_ts
    _ollama_available = None
    _ollama_probe_ts = 0.0
