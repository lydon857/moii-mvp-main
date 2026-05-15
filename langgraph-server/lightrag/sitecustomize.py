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


_TARGET_ATTR = "_process_extract_entities"


def _patch_module(core) -> None:
    global _patched
    if _patched:
        return
    if not hasattr(core, "LightRAG"):
        return  # 还没到能 patch 的状态，等下一次 import 再试

    # 硬校验：目标方法必须真存在，否则 monkey-patch 等于无声添加一个永不被调的方法。
    # 这是 lightrag 升级（image: :latest 浮动）后最可能的静默失败模式 ——
    # KG 抽取会被悄悄重新启用，LLM 调用爆炸 / 成本飙升。立刻让它响。
    if not hasattr(core.LightRAG, _TARGET_ATTR):
        _logger.error(
            "[skip-kg-patch] FATAL: LightRAG.%s 不存在 —— lightrag 可能已升级并改名/重构。"
            "KG 抽取将被启用，请立即回滚 image tag 或更新本 patch 的 _TARGET_ATTR。",
            _TARGET_ATTR,
        )
        raise RuntimeError(
            f"sitecustomize: LightRAG.{_TARGET_ATTR} missing — refusing to start with "
            "silently disabled naive-RAG patch. Pin lightrag image or update sitecustomize.py."
        )

    async def _skip_extract(self, chunk, pipeline_status=None, pipeline_status_lock=None):
        if pipeline_status is not None and pipeline_status_lock is not None:
            msg = "[skip-kg-patch] Entity/relation extraction skipped (naive ingest)."
            async with pipeline_status_lock:
                pipeline_status["latest_message"] = msg
                pipeline_status["history_messages"].append(msg)
        return []

    setattr(core.LightRAG, _TARGET_ATTR, _skip_extract)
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
