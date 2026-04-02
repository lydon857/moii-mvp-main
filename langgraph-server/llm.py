"""
8PClaw v8 — LLM 统一接口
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


async def get_llm(
    temperature: float | None = None,
    json_mode: bool = False,
) -> BaseChatModel:
    """
    获取 LLM 实例。策略:
    1. 优先 DeepSeek 云端（质量高、速度快）
    2. DeepSeek 不可用 → 本地 Ollama 兜底
    3. 都不可用 → 强制尝试 Ollama
    """
    # 优先 DeepSeek 云端
    if DEEPSEEK_API_KEY:
        return _get_deepseek_llm(temperature=temperature, json_mode=json_mode)

    # 兜底 Ollama 本地
    if await _check_ollama():
        logger.info("🔄 DeepSeek 未配置，使用本地 Ollama 兜底")
        return _get_ollama_llm(temperature=temperature, json_mode=json_mode)

    # 都不行，强制尝试 Ollama
    logger.warning("⚠️ DeepSeek 和 Ollama 均不可用，强制尝试 Ollama")
    return _get_ollama_llm(temperature=temperature, json_mode=json_mode)


def reset_ollama_cache():
    """重置 Ollama 可用性缓存（用于运行时 Ollama 恢复后重新探测）"""
    global _ollama_available, _ollama_probe_ts
    _ollama_available = None
    _ollama_probe_ts = 0.0
