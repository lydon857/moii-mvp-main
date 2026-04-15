"""轻量指标收集器。

Prometheus 正式接入见 /metrics 端点（prometheus-fastapi-instrumentator）。
本模块存放与业务语义强相关、需要手动埋点的计数器（如 site_id 缺失、
deprecation 命中次数），Prometheus Counter 在 main.py 初始化时注册。

容错设计：prometheus_client 未装 / 初始化失败时，降级为内存 dict，
保证埋点调用永不抛异常。
"""

from __future__ import annotations

import logging
from collections import defaultdict
from threading import Lock

logger = logging.getLogger(__name__)

# 内存 fallback：prometheus 未就绪时照样能计数（/health 可查看）
_fallback_counts: dict[str, int] = defaultdict(int)
_lock = Lock()

# Prometheus Counter 句柄（main.py 初始化后注入），None 时走 fallback
_prom_missing_site_id = None
_prom_deprecated_hit = None


def register_prometheus(counter_missing_site_id, counter_deprecated_hit) -> None:
    """由 main.py 在 Prometheus 初始化后调用，注入真正的 Counter。"""
    global _prom_missing_site_id, _prom_deprecated_hit
    _prom_missing_site_id = counter_missing_site_id
    _prom_deprecated_hit = counter_deprecated_hit


def inc_missing_site_id(endpoint: str) -> None:
    """site_id 缺失计数。endpoint: chat_messages / mcp_multi_agent / agent_chat"""
    try:
        if _prom_missing_site_id is not None:
            _prom_missing_site_id.labels(endpoint=endpoint).inc()
    except Exception:
        pass
    with _lock:
        _fallback_counts[f"missing_site_id:{endpoint}"] += 1


def inc_deprecated_hit(endpoint: str) -> None:
    """deprecated 接口命中计数。"""
    try:
        if _prom_deprecated_hit is not None:
            _prom_deprecated_hit.labels(endpoint=endpoint).inc()
    except Exception:
        pass
    with _lock:
        _fallback_counts[f"deprecated_hit:{endpoint}"] += 1


def snapshot() -> dict[str, int]:
    """返回当前 fallback 计数器快照（供 /health?verbose=1 之类）。"""
    with _lock:
        return dict(_fallback_counts)
