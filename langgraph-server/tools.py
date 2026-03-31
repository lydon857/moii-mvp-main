"""
8PClaw v8 — 统一工具注册表
对 4 个 Mock API + Dify KB API 的 HTTP 封装，executor 节点通过 tool_name 调用
"""

from __future__ import annotations

import httpx

from config import (
    BILLING_API_URL,
    MAINTENANCE_API_URL,
    MENU_API_URL,
    MEMORY_API_URL,
    DIFY_API_BASE,
    DIFY_DATASET_API_KEY,
    DIFY_GAME_KB_ID,
    DIFY_FAQ_KB_ID,
    DIFY_RAG_TOP_K,
    DIFY_RAG_SCORE_THRESHOLD,
    EXECUTOR_TIMEOUT,
)

# ── HTTP client（复用连接池） ───────────────────────────
_client: httpx.AsyncClient | None = None


async def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=EXECUTOR_TIMEOUT)
    return _client


async def close_client():
    global _client
    if _client and not _client.is_closed:
        await _client.aclose()
        _client = None


# ── 工具定义 ─────────────────────────────────────────────

TOOL_REGISTRY: dict[str, dict] = {
    # ── 计费 ──
    "billing.balance": {
        "description": "查询会员余额（总余额/网费/奖励/预计剩余时长）",
        "required_args": ["paper_id"],
    },
    "billing.consume": {
        "description": "查询消费流水（真实8圈接口，金额已转元）",
        "required_args": ["paper_id"],
        "optional_args": ["days", "limit"],
    },
    "billing.package": {
        "description": "查询套餐列表（真实8圈接口，金额已转元）",
        "required_args": ["paper_id"],
    },
    "billing.session": {
        "description": "根据机器号查询当前上机状态",
        "required_args": ["machine_id"],
    },
    # ── 故障 ──
    "fault.status": {
        "description": "查询机器运行状态（在线/CPU/内存/IP）",
        "required_args": ["machine_id"],
    },
    "fault.report": {
        "description": "报告机器故障，返回工单号",
        "required_args": ["machine_id", "reason"],
    },
    "fault.restart": {
        "description": "远程重启机器",
        "required_args": ["machine_id"],
    },
    # ── 餐饮 ──
    "food.menu": {
        "description": "获取完整菜单（饮品/零食/简餐/套餐）",
        "required_args": [],
    },
    "food.hot": {
        "description": "获取热销商品列表",
        "required_args": [],
    },
    "food.order": {
        "description": "下单点餐",
        "required_args": ["card_id", "items"],
    },
    # ── RAG 检索 ──
    "rag.game": {
        "description": "从游戏推荐知识库检索相关内容",
        "required_args": ["query"],
    },
    "rag.faq": {
        "description": "从网吧FAQ知识库检索相关内容",
        "required_args": ["query"],
    },
    # ── 记忆 ──
    "memory.get": {
        "description": "获取用户画像和最近行为摘要",
        "required_args": ["user_id"],
        "optional_args": ["days"],
    },
    "memory.save_action": {
        "description": "记录用户行为事件",
        "required_args": ["user_id", "action_type"],
        "optional_args": ["store_id", "session_id", "content", "text_content"],
    },
}


# ── 工具执行函数 ─────────────────────────────────────────

async def execute_tool(tool_name: str, args: dict) -> dict:
    """
    根据 tool_name 路由到对应的 HTTP 调用。
    返回 {"success": True, "data": {...}} 或 {"success": False, "error": "..."}
    """
    try:
        client = await get_client()

        # ── 计费 API ──
        if tool_name == "billing.balance":
            resp = await client.get(f"{BILLING_API_URL}/api/balance/{args['paper_id']}")
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        elif tool_name == "billing.consume":
            params = {}
            if "days" in args:
                params["days"] = args["days"]
            if "limit" in args:
                params["limit"] = args["limit"]
            resp = await client.get(
                f"{BILLING_API_URL}/api/consume/{args['paper_id']}", params=params
            )
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        elif tool_name == "billing.package":
            resp = await client.get(f"{BILLING_API_URL}/api/package/{args['paper_id']}")
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        elif tool_name == "billing.session":
            resp = await client.get(
                f"{BILLING_API_URL}/api/session/{args['machine_id']}"
            )
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        # ── 故障 API ──
        elif tool_name == "fault.status":
            resp = await client.get(
                f"{MAINTENANCE_API_URL}/api/machine/{args['machine_id']}"
            )
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        elif tool_name == "fault.report":
            resp = await client.post(
                f"{MAINTENANCE_API_URL}/api/machine/{args['machine_id']}/report",
                json={"reason": args["reason"]},
            )
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        elif tool_name == "fault.restart":
            resp = await client.post(
                f"{MAINTENANCE_API_URL}/api/machine/{args['machine_id']}/restart"
            )
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        # ── 餐饮 API ──
        elif tool_name == "food.menu":
            resp = await client.get(f"{MENU_API_URL}/api/products")
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        elif tool_name == "food.hot":
            resp = await client.get(f"{MENU_API_URL}/api/products/hot")
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        elif tool_name == "food.order":
            resp = await client.post(
                f"{MENU_API_URL}/api/order",
                json={"card_id": args["card_id"], "items": args["items"]},
            )
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        # ── Dify RAG ──
        elif tool_name == "rag.game":
            return await _dify_retrieve(DIFY_GAME_KB_ID, args["query"])

        elif tool_name == "rag.faq":
            return await _dify_retrieve(DIFY_FAQ_KB_ID, args["query"])

        # ── 记忆 API ──
        elif tool_name == "memory.get":
            params = {"days": args.get("days", 30)}
            resp = await client.get(
                f"{MEMORY_API_URL}/api/memory/{args['user_id']}", params=params
            )
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        elif tool_name == "memory.save_action":
            body = {
                "user_id": args["user_id"],
                "action_type": args["action_type"],
            }
            for k in ("store_id", "session_id", "content", "text_content"):
                if k in args:
                    body[k] = args[k]
            resp = await client.post(
                f"{MEMORY_API_URL}/api/memory/{args['user_id']}/action", json=body
            )
            resp.raise_for_status()
            return {"success": True, "data": resp.json()}

        else:
            return {"success": False, "error": f"未知工具: {tool_name}"}

    except httpx.HTTPStatusError as e:
        return {"success": False, "error": f"HTTP {e.response.status_code}: {e.response.text[:200]}"}
    except httpx.TimeoutException:
        return {"success": False, "error": f"工具 {tool_name} 超时"}
    except Exception as e:
        return {"success": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}


async def _dify_retrieve(dataset_id: str, query: str) -> dict:
    """
    调用 Dify Knowledge Base Retrieval API（POST /datasets/{id}/retrieve）。
    参考文档：https://docs.dify.ai/api-reference/knowledge/retrieve-segments
    """
    if not dataset_id or not DIFY_DATASET_API_KEY:
        return {"success": False, "error": "Dify KB 未配置 (dataset_id 或 api_key 为空)"}

    client = await get_client()
    try:
        resp = await client.post(
            f"{DIFY_API_BASE}/datasets/{dataset_id}/retrieve",
            headers={"Authorization": f"Bearer {DIFY_DATASET_API_KEY}"},
            json={
                "query": query[:250],  # 官方文档限制 maxLength: 250
                "retrieval_model": {
                    "search_method": "hybrid_search",
                    "reranking_enable": False,  # 关闭 reranking（本地无 reranking 模型时）
                    "top_k": DIFY_RAG_TOP_K,
                    "score_threshold_enabled": True,
                    "score_threshold": DIFY_RAG_SCORE_THRESHOLD,
                },
            },
        )
        resp.raise_for_status()
    except Exception as e:
        # RAG 降级：检索失败不阻塞主流程
        return {"success": False, "error": f"Dify KB 检索失败: {str(e)[:200]}"}

    data = resp.json()
    records = data.get("records", [])

    chunks = []
    for r in records:
        segment = r.get("segment", {})
        content = segment.get("content", "")
        score = r.get("score", 0)
        doc_name = segment.get("document", {}).get("name", "")
        if content:
            chunks.append({
                "content": content,
                "score": round(score, 3),
                "source": doc_name,
            })

    # 按分数排序
    chunks.sort(key=lambda x: x["score"], reverse=True)

    return {"success": True, "data": {"chunks": chunks, "total": len(chunks)}}
