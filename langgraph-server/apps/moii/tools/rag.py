"""RAG 检索工具 — 支持 Dify KB / LightRAG naive / dual 灰度三种后端

切换见 RAG_BACKEND 环境变量（core/config.py）：
- dify      : 走 Dify KB，keyword_search（W1-W2 兜底）
- lightrag  : 走 LightRAG naive 向量检索（W3+ 生产主路径）
- dual      : 两边并行，主返回 lightrag、旁路日志对比（W2 灰度）
"""

from __future__ import annotations

import asyncio
import json
import logging
import re

from core.config import (
    DIFY_API_BASE, DIFY_DATASET_API_KEY,
    DIFY_GAME_KB_ID, DIFY_FAQ_KB_ID,
    DIFY_BILLING_KB_ID, DIFY_TROUBLE_KB_ID,
    DIFY_RAG_TOP_K, DIFY_RAG_SCORE_THRESHOLD, DIFY_RAG_SEARCH_METHOD,
    RAG_BACKEND, LIGHTRAG_BASE_URL, LIGHTRAG_MODE, LIGHTRAG_TOP_K,
    LIGHTRAG_TIMEOUT, LIGHTRAG_API_KEY,
)
from apps.moii.tools.http_helper import request_upstream
from engine.tool_registry import register_tool, UpstreamError

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# Dify KB 后端
# ─────────────────────────────────────────────────────────────

async def _dify_retrieve(dataset_id: str, query: str, client) -> dict:
    """调用 Dify Knowledge Base Retrieval API"""
    if not dataset_id:
        # KB 未配置时返空 chunks 不抛错，让上层走 skill prompt 兜底
        return {"chunks": [], "total": 0, "_kb_unset": True}
    if not DIFY_DATASET_API_KEY:
        raise UpstreamError("Dify KB 未配置 (api_key 为空)", tool_name="rag")

    # Dify 后端无论 search_method 是什么都强制要 score_threshold_enabled / score_threshold，
    # keyword_search 时阈值无意义但字段必须存在，否则 Dify 抛 KeyError 500
    is_keyword = DIFY_RAG_SEARCH_METHOD == "keyword_search"
    retrieval_model = {
        "search_method": DIFY_RAG_SEARCH_METHOD,
        "reranking_enable": False,
        "top_k": DIFY_RAG_TOP_K,
        "score_threshold_enabled": False if is_keyword else True,
        "score_threshold": 0.0 if is_keyword else DIFY_RAG_SCORE_THRESHOLD,
    }

    data = await request_upstream(
        client, "POST", DIFY_API_BASE,
        f"/datasets/{dataset_id}/retrieve",
        headers={"Authorization": f"Bearer {DIFY_DATASET_API_KEY}"},
        json={"query": query[:250], "retrieval_model": retrieval_model},
    )
    records = data.get("records", [])

    chunks = []
    for r in records:
        segment = r.get("segment", {})
        content = segment.get("content", "")
        answer = segment.get("answer", "")
        score = r.get("score", 0)
        doc_name = segment.get("document", {}).get("name", "")
        # Q&A 模式：content 是问题，answer 是答案，合并使用
        full_content = f"{content}\n{answer}" if answer else content
        if full_content:
            chunks.append({"content": full_content, "score": round(score, 3), "source": doc_name})

    chunks.sort(key=lambda x: x["score"], reverse=True)
    return {"chunks": chunks, "total": len(chunks), "backend": "dify"}


# ─────────────────────────────────────────────────────────────
# LightRAG 后端（naive 模式）
# ─────────────────────────────────────────────────────────────

async def _lightrag_retrieve(namespace: str, query: str, client) -> dict:
    """调用 LightRAG /query 接口，mode=naive

    namespace 用于日志归因（game / faq / stores ...）。naive 模式本身不分 namespace —
    所有文档在同一向量空间，通过 description tag 保留来源（见 ingest_to_lightrag.py）。
    """
    headers = {}
    if LIGHTRAG_API_KEY:
        headers["Authorization"] = f"Bearer {LIGHTRAG_API_KEY}"

    data = await request_upstream(
        client, "POST", LIGHTRAG_BASE_URL,
        "/query",
        headers=headers,
        json={
            "query": query[:500],
            "mode": LIGHTRAG_MODE,
            # top_k 在 LightRAG 1.4.x 里是 entity 数（naive 模式不用图，无意义）；
            # 真正限文本块数的是 chunk_top_k，本次显式传以避免被 LightRAG 默认值
            # 限到 ~4 chunks（同 query 复测 chunk_top_k=12 时 pricing.md 进 top10）
            "top_k": LIGHTRAG_TOP_K,
            "chunk_top_k": LIGHTRAG_TOP_K,
            "include_chunk_content": True,  # 让 references 带 content，不用解 response.json_block
            "include_references": True,
            "only_need_context": True,  # 只要召回 chunk，不走 LightRAG 内置生成
        },
        timeout=LIGHTRAG_TIMEOUT,
    )
    chunks = _normalize_lightrag_chunks(data, namespace)
    return {"chunks": chunks, "total": len(chunks), "backend": "lightrag"}


_JSON_BLOCK_RE = re.compile(r"```json\s*\n(.+?)```", re.DOTALL)


def _normalize_lightrag_chunks(data: dict, namespace: str) -> list[dict]:
    """把 LightRAG 多种返回格式规整成与 Dify 同构的 chunk list

    observed format (LightRAG ~1.4.x, naive + only_need_context=True):
        {
          "response": "\\nDocument Chunks (...):\\n\\n```json\\n"
                      "{\\"reference_id\\": \\"1\\", \\"content\\": \\"...\\"}\\n"
                      "{\\"reference_id\\": \\"2\\", \\"content\\": \\"...\\"}\\n"
                      "```\\n\\nReference Document List ...",
          "references": [
            {"reference_id": "1", "file_path": "game/x.md#3", "content": null},
            ...
          ]
        }
    """
    if not isinstance(data, dict):
        return []

    # 把 references 里 reference_id → file_path 建索引（PR #122 后 ingest 修好
    # file_source，doc_status.file_path 落到 "相对路径#段号"；这里把它带到 chunks
    # 的 source 字段，dify_compat 才能回填 retriever_resources 的 document_name）
    refs_by_id: dict[str, str] = {}
    for ref in data.get("references") or []:
        if isinstance(ref, dict):
            rid = str(ref.get("reference_id", "")).strip()
            fp = ref.get("file_path") or ""
            if rid and fp:
                refs_by_id[rid] = fp

    # 优先用 references 列表（include_chunk_content=true 后 content 不为 null）—
    # 不再受 LightRAG response.json_block 默认限 ~4 chunks 影响。
    # content 可能是 str / list[str]（不同 LightRAG 版本不一致），都规整成 str。
    refs_with_content: list[dict] = []
    for ref in data.get("references") or []:
        if not isinstance(ref, dict):
            continue
        c = ref.get("content")
        if isinstance(c, list):
            c = "\n".join(str(x) for x in c if x)
        if not isinstance(c, str) or not c.strip():
            continue
        rid = str(ref.get("reference_id", "")).strip()
        fp = ref.get("file_path") or ""
        refs_with_content.append({
            "content": c,
            "score": 0.0,
            "source": fp or rid or namespace,
        })
    if refs_with_content:
        return refs_with_content[:LIGHTRAG_TOP_K]

    resp = data.get("response")
    if isinstance(resp, str) and resp:
        chunks: list[dict] = []
        match = _JSON_BLOCK_RE.search(resp)
        if match:
            for line in match.group(1).strip().splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                content = obj.get("content", "")
                if not content:
                    continue
                rid = str(obj.get("reference_id", "")).strip()
                # 优先 file_path（真实 .md#段号），退到 reference_id（数字），再到 namespace
                source = refs_by_id.get(rid) or rid or namespace
                chunks.append({
                    "content": content,
                    "score": 0.0,  # LightRAG naive 不在响应里暴露相似度分数
                    "source": source,
                })
            if chunks:
                return chunks[:LIGHTRAG_TOP_K]
        # fallback：没有识别到 json 代码块，按空行切当作单段上下文
        # 字符数下限剔除 "Reference Document List" / 单行标题 / 分隔符等噪音段落，
        # 避免把错误消息或 prompt 残留当 chunk 喂给 LLM
        parts = [
            p.strip() for p in resp.split("\n\n")
            if p.strip() and len(p.strip()) > 20
        ]
        return [
            {"content": p, "score": 0.0, "source": namespace}
            for p in parts[:LIGHTRAG_TOP_K]
        ]

    # 另一种可能：直接返回 chunks list（未来版本 / 不同模式）
    if isinstance(data.get("chunks"), list):
        return [
            {
                "content": c.get("content", ""),
                "score": round(c.get("score", 0.0), 3),
                "source": c.get("source") or namespace,
            }
            for c in data["chunks"] if c.get("content")
        ][:LIGHTRAG_TOP_K]
    return []


# ─────────────────────────────────────────────────────────────
# 后端分发
# ─────────────────────────────────────────────────────────────

async def _dual_retrieve(namespace: str, dataset_id: str, query: str, client) -> dict:
    """灰度双跑：并行打两边，主返回 lightrag（失败则回退 dify），旁路日志对比"""
    lr_task = asyncio.create_task(_lightrag_retrieve(namespace, query, client))
    df_task = asyncio.create_task(_dify_retrieve(dataset_id, query, client))
    lr, df = await asyncio.gather(lr_task, df_task, return_exceptions=True)

    # 旁路日志：供离线对比（Langfuse / jsonl 日志均可聚合）
    logger.info(
        "rag.dual_compare namespace=%s query=%r lightrag=%s dify=%s",
        namespace,
        query[:80],
        _summarize_result(lr),
        _summarize_result(df),
    )

    # 主返回：lightrag 成功则用 lightrag，否则回退 dify
    if isinstance(lr, dict):
        return lr
    if isinstance(df, dict):
        return df
    # 两边都失败，抛 lightrag 的异常（W2 灰度期更关注 lightrag 问题）
    raise lr if isinstance(lr, BaseException) else df


def _summarize_result(r) -> str:
    if isinstance(r, Exception):
        return f"error:{type(r).__name__}"
    if isinstance(r, dict):
        n = r.get("total", 0)
        first_len = len(r.get("chunks", [{}])[0].get("content", "")) if r.get("chunks") else 0
        return f"total={n},first_len={first_len}"
    return "unknown"


async def _retrieve(namespace: str, dataset_id: str, query: str, client) -> dict:
    """根据 RAG_BACKEND 分发到对应后端"""
    if RAG_BACKEND == "lightrag":
        return await _lightrag_retrieve(namespace, query, client)
    if RAG_BACKEND == "dual":
        return await _dual_retrieve(namespace, dataset_id, query, client)
    # 默认 dify
    return await _dify_retrieve(dataset_id, query, client)


# ─────────────────────────────────────────────────────────────
# 工具注册
# ─────────────────────────────────────────────────────────────

@register_tool(
    "rag.game",
    description="从游戏推荐知识库检索相关内容",
    required_args=["query"],
    retries=1,
)
async def rag_game(args: dict, client) -> dict:
    return await _retrieve("game", DIFY_GAME_KB_ID, args["query"], client)


@register_tool(
    "rag.faq",
    description="从网吧FAQ知识库检索相关内容",
    required_args=["query"],
    retries=1,
)
async def rag_faq(args: dict, client) -> dict:
    return await _retrieve("faq", DIFY_FAQ_KB_ID, args["query"], client)


@register_tool(
    "rag.billing",
    description="从计费/会员规则知识库检索（金卡升级/充值套餐/退款规则等）",
    required_args=["query"],
    retries=1,
)
async def rag_billing(args: dict, client) -> dict:
    return await _retrieve("billing", DIFY_BILLING_KB_ID, args["query"], client)


@register_tool(
    "rag.trouble",
    description="从故障排查知识库检索（蓝屏/卡顿/网络/外设等问题诊断步骤）",
    required_args=["query"],
    retries=1,
)
async def rag_trouble(args: dict, client) -> dict:
    return await _retrieve("trouble", DIFY_TROUBLE_KB_ID, args["query"], client)
