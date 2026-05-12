"""LightRAG 1.4.x 容器侧 monkey-patch：
ingest 阶段跳过实体/关系抽取，仅保留 chunk 切分 + embedding（朴素向量 RAG）。

挂载路径：/app/sitecustomize.py（容器 PYTHONPATH=/app）
触发时机：Python 解释器启动时自动 import sitecustomize；
         sitecustomize 自身运行时 lightrag 还没加载，
         所以装一个 import hook，等 lightrag.lightrag 进入 sys.modules
         的瞬间再 patch（用 sys.modules 取，避免重入式 import）。

效果：
  - LightRAG._process_extract_entities → 直接返回 []，不调 LLM 抽 KG
  - chunks_vdb / text_chunks 仍正常构建
  - 配套：bot8p 的 LIGHTRAG_QUERY_MODE 必须设为 naive（仅向量）
"""
from __future__ import annotations

import builtins
import logging
import sys

_logger = logging.getLogger("lightrag-skip-kg-patch")
_orig_import = builtins.__import__
_patched = False


def _patch_module(core) -> None:
    global _patched
    if _patched or not hasattr(core, "LightRAG"):
        return

    async def _skip_extract(self, chunk, pipeline_status=None, pipeline_status_lock=None):
        if pipeline_status is not None and pipeline_status_lock is not None:
            msg = "[skip-kg-patch] Entity/relation extraction skipped (naive ingest)."
            async with pipeline_status_lock:
                pipeline_status["latest_message"] = msg
                pipeline_status["history_messages"].append(msg)
        return []

    core.LightRAG._process_extract_entities = _skip_extract
    _patched = True
    _logger.warning("[skip-kg-patch] LightRAG entity/relation extraction disabled.")


def _hooked_import(name, *args, **kwargs):
    module = _orig_import(name, *args, **kwargs)
    if not _patched:
        # 用 sys.modules 而非再次 import，避免 hook 自递归。
        core_mod = sys.modules.get("lightrag.lightrag")
        if core_mod is not None:
            _patch_module(core_mod)
    return module


builtins.__import__ = _hooked_import
