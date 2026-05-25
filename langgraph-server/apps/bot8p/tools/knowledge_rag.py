"""bot8p 店长知识库 RAG 工具 — LightRAG Server 后端。

LightRAG 在独立容器跑（见 langgraph-server/lightrag/README.md），bot8p 通过
HTTP 调用 `POST /query` 检索 4 份店长权威文档（计费/团购/故障/用户端）。

工具名: `knowledge.retrieve`
返回:    {"chunks": [{"content", "score", "source"}], "total": int}
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from core.config import (
    LIGHTRAG_BOT8P_BASE_URL,
    LIGHTRAG_BOT8P_API_KEY,
    LIGHTRAG_BOT8P_QUERY_MODE,
    LIGHTRAG_BOT8P_TOP_K,
    LIGHTRAG_BOT8P_TIMEOUT,
)
from engine.tool_registry import register_tool, UpstreamError

logger = logging.getLogger(__name__)


def _parse_response_markdown(response_text: str, ref_map: dict[str, str]) -> list[dict[str, Any]]:
    """LightRAG 1.4.x 在 only_need_context=True 时返回的 response 是
    包含三段 ```json 的 markdown：

      Knowledge Graph Data (Entity):    ```json {entity..} ```
      Knowledge Graph Data (Relationship): ```json {entity1, entity2..} ```
      Document Chunks (...):            ```json {reference_id, content} ```

    每个 ```json 块里是 NDJSON（一行一个 JSON），不是 JSON 数组。
    chunk 行只带 reference_id，真实 file_path 在 payload['references'] 里，
    通过 ref_map (reference_id → file_path) 还原 source。
    """
    chunks: list[dict[str, Any]] = []
    if not response_text:
        return chunks

    pattern = re.compile(
        r"Document Chunks[^\n]*\n+```json\s*\n(.*?)\n```",
        re.DOTALL,
    )
    m = pattern.search(response_text)
    if not m:
        return chunks

    body = m.group(1)
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        content = (obj.get("content") or "").strip()
        if not content:
            continue
        ref_id = str(obj.get("reference_id") or "").strip()
        source = ref_map.get(ref_id, "") if ref_id else ""
        # LightRAG 1.4 only_need_context 不带 chunk-level score，
        # 命中即视为有效（默认 1.0），避免 skill.md 兜底误判为低分。
        chunks.append({
            "content": content,
            "score": round(float(obj.get("score", 1.0)), 3),
            "source": source,
        })

    return chunks


def _normalize_chunks(payload: dict[str, Any]) -> dict[str, Any]:
    """LightRAG 返回结构变体很多，统一压成 {chunks, total}。

    1.4.x（当前）：only_need_context=True 时返回
      ``{"response": "<markdown 三段>", "references": [...]}``
      —— 从 markdown 的 Document Chunks 段抠 JSON。
    老版本兼容：仍处理 `context` / `data` / `records` / `results` 数组。
    """
    chunks: list[dict[str, Any]] = []

    # 老版本：直接是 chunk 列表
    for key in ("context", "data", "records", "results"):
        items = payload.get(key)
        if isinstance(items, list) and items:
            for item in items:
                if not isinstance(item, dict):
                    continue
                content = (
                    item.get("content")
                    or item.get("text")
                    or item.get("chunk")
                    or ""
                )
                if not content:
                    continue
                chunks.append({
                    "content": str(content).strip(),
                    "score": round(float(item.get("score", 0.0)), 3),
                    "source": str(
                        item.get("source")
                        or item.get("file_path")
                        or item.get("description")
                        or item.get("doc_name")
                        or ""
                    ),
                })
            break

    # 1.4.x：先建 reference_id → file_path 映射
    ref_map: dict[str, str] = {}
    refs = payload.get("references")
    if isinstance(refs, list):
        for r in refs:
            if not isinstance(r, dict):
                continue
            rid = str(r.get("reference_id") or "").strip()
            fp = str(r.get("file_path") or "").strip()
            if rid and fp and fp != "unknown_source":
                ref_map[rid] = fp

    if not chunks:
        chunks = _parse_response_markdown(payload.get("response") or "", ref_map)

    # 清掉占位符 unknown_source
    for c in chunks:
        if c["source"] == "unknown_source":
            c["source"] = ""

    # 还是空（极端：response 里没 chunks 段，比如 mode=bypass / 拒答）
    if not chunks:
        synth = payload.get("response") or payload.get("answer") or ""
        if synth.strip():
            chunks.append({
                "content": synth.strip(),
                "score": 0.0,  # 0 触发 skill.md 的 score<0.3 兜底拒答
                "source": "",
            })

    chunks.sort(key=lambda c: c["score"], reverse=True)
    return {"chunks": chunks, "total": len(chunks)}


@register_tool(
    "knowledge.retrieve",
    description=(
        "从店长知识库（计费/团购/故障/用户端 4 份文档）检索业务规则与操作指南。"
        "业务规则/流程/操作类问题必须调用此工具，query 取用户原句关键词或自然语言。"
        "返回 chunks: [{content, score, source}]，按 score 降序。"
    ),
    required_args=["query"],
    retries=1,
    intent_categories=["knowledge"],
)
async def knowledge_retrieve(args: dict[str, Any], client: httpx.AsyncClient) -> dict[str, Any]:
    if not LIGHTRAG_BOT8P_BASE_URL:
        raise UpstreamError(
            "LIGHTRAG_BOT8P_BASE_URL 未配置，knowledge.retrieve 不可用",
            tool_name="knowledge.retrieve",
        )

    query = (args.get("query") or "").strip()
    if not query:
        raise UpstreamError("query 不能为空", tool_name="knowledge.retrieve")

    headers = {"Content-Type": "application/json"}
    if LIGHTRAG_BOT8P_API_KEY:
        headers["X-API-Key"] = LIGHTRAG_BOT8P_API_KEY

    body = {
        "query": query[:500],
        "mode": LIGHTRAG_BOT8P_QUERY_MODE,
        "top_k": LIGHTRAG_BOT8P_TOP_K,
        # 告诉 LightRAG 把检索片段一并返回，不只给合成答案，
        # 让 bot8p 的 LLM 拿到带 source 的 chunks 引用文档名。
        "only_need_context": True,
    }

    url = f"{LIGHTRAG_BOT8P_BASE_URL.rstrip('/')}/query"
    try:
        resp = await client.post(url, json=body, headers=headers, timeout=LIGHTRAG_BOT8P_TIMEOUT)
    except Exception as e:
        raise UpstreamError(
            f"LightRAG 连接失败: {e}", tool_name="knowledge.retrieve"
        ) from e

    if resp.status_code != 200:
        raise UpstreamError(
            f"LightRAG HTTP {resp.status_code}: {resp.text[:300]}",
            tool_name="knowledge.retrieve",
        )

    try:
        payload = resp.json()
    except ValueError as e:
        raise UpstreamError(
            f"LightRAG 返回非 JSON: {resp.text[:300]}",
            tool_name="knowledge.retrieve",
        ) from e

    return _normalize_chunks(payload)
