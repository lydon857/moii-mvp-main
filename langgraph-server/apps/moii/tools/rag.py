"""RAG 检索工具 — Dify Knowledge Base"""

from core.config import (
    DIFY_API_BASE, DIFY_DATASET_API_KEY,
    DIFY_GAME_KB_ID, DIFY_FAQ_KB_ID,
    DIFY_BILLING_KB_ID, DIFY_TROUBLE_KB_ID,
    DIFY_RAG_TOP_K, DIFY_RAG_SCORE_THRESHOLD, DIFY_RAG_SEARCH_METHOD,
)
from apps.moii.tools.http_helper import request_upstream
from engine.tool_registry import register_tool, UpstreamError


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
    return {"chunks": chunks, "total": len(chunks)}


@register_tool(
    "rag.game",
    description="从游戏推荐知识库检索相关内容",
    required_args=["query"],
    retries=1,
)
async def rag_game(args: dict, client) -> dict:
    return await _dify_retrieve(DIFY_GAME_KB_ID, args["query"], client)


@register_tool(
    "rag.faq",
    description="从网吧FAQ知识库检索相关内容",
    required_args=["query"],
    retries=1,
)
async def rag_faq(args: dict, client) -> dict:
    return await _dify_retrieve(DIFY_FAQ_KB_ID, args["query"], client)


@register_tool(
    "rag.billing",
    description="从计费/会员规则知识库检索（金卡升级/充值套餐/退款规则等）",
    required_args=["query"],
    retries=1,
)
async def rag_billing(args: dict, client) -> dict:
    return await _dify_retrieve(DIFY_BILLING_KB_ID, args["query"], client)


@register_tool(
    "rag.trouble",
    description="从故障排查知识库检索（蓝屏/卡顿/网络/外设等问题诊断步骤）",
    required_args=["query"],
    retries=1,
)
async def rag_trouble(args: dict, client) -> dict:
    return await _dify_retrieve(DIFY_TROUBLE_KB_ID, args["query"], client)
