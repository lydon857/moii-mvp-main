"""
8PClaw v8 — MCP SSE 标准协议实现
符合 Model Context Protocol 规范，供 Dify 原生 MCP 客户端连接

协议流程:
  1. Dify GET /sse → SSE 流，服务端发 event:endpoint data:/messages?session_id=xxx
  2. Dify POST /messages?session_id=xxx → JSON-RPC 2.0 请求
     - initialize → 返回 server info + capabilities
     - tools/list → 返回工具列表
     - tools/call → 执行工具调用
  3. 响应通过 SSE 流的 event:message 推回给 Dify
"""

from __future__ import annotations

import json
import logging
import hashlib
import uuid
import asyncio
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse, JSONResponse

from graph import compiled_graph
from langchain_core.messages import HumanMessage
from nodes.intake import intake_node
from nodes.router import router_node
from session_store import save_session

logger = logging.getLogger(__name__)

router = APIRouter(tags=["MCP-SSE"])

# 会话存储: session_id → asyncio.Queue (用于把 JSON-RPC 响应推回 SSE 流)
_sessions: dict[str, asyncio.Queue] = {}

SERVER_INFO = {
    "name": "8pclaw-langgraph",
    "version": "0.1.0",
}

CAPABILITIES = {
    "tools": {"listChanged": False},
}

TOOLS = [
    {
        "name": "multi_agent_run",
        "description": (
            "全能 Agent 编排。传入用户消息（query 已含上下文如 paper_id 等），"
            "自动识别意图、分派专业 Agent、融合结果返回。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "用户消息（已含上下文信息）"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "smart_route",
        "description": "智能意图分析。返回意图分类、置信度、是否多意图。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "用户消息"},
            },
            "required": ["query"],
        },
    },
]


# ═══════════════════════════════════════════════════════════
# SSE 端点 — Dify 连接入口
# ═══════════════════════════════════════════════════════════

@router.get("/sse")
async def sse_endpoint(request: Request):
    """MCP SSE 端点。Dify 连接后，先收到 endpoint 事件，再通过该 endpoint 发 JSON-RPC。"""
    session_id = str(uuid.uuid4())
    q: asyncio.Queue = asyncio.Queue()
    _sessions[session_id] = q
    logger.info(f"MCP SSE session created: {session_id}")

    async def event_stream():
        try:
            # 第一条消息: 告知 Dify JSON-RPC 端点地址
            yield f"event: endpoint\ndata: /messages?session_id={session_id}\n\n"

            # 持续等待响应并推送
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=30)
                    if msg is None:
                        break
                    yield f"event: message\ndata: {json.dumps(msg, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    # 发心跳保持连接
                    yield ": keepalive\n\n"
        finally:
            _sessions.pop(session_id, None)
            logger.info(f"MCP SSE session closed: {session_id}")

    return StreamingResponse(event_stream(), media_type="text/event-stream")


# ═══════════════════════════════════════════════════════════
# JSON-RPC 端点 — Dify 发请求到这里
# ═══════════════════════════════════════════════════════════

@router.post("/messages")
async def messages_endpoint(request: Request, session_id: str = ""):
    """处理 Dify 发来的 JSON-RPC 2.0 请求"""
    body = await request.json()
    jsonrpc = body.get("jsonrpc", "2.0")
    method = body.get("method", "")
    params = body.get("params", {})
    req_id = body.get("id")

    logger.info(f"MCP JSON-RPC: method={method} id={req_id} session={session_id} params={json.dumps(params, ensure_ascii=False)[:500]}")

    # 处理请求
    try:
        if method == "initialize":
            result = _handle_initialize(params)
        elif method == "notifications/initialized":
            # 客户端确认初始化完成，无需响应
            return JSONResponse(content={"jsonrpc": "2.0", "result": {}, "id": req_id})
        elif method == "tools/list":
            result = _handle_list_tools()
        elif method == "tools/call":
            result = await _handle_call_tool(params)
        elif method == "ping":
            result = {}
        else:
            result = _make_error(-32601, f"Method not found: {method}")
            response = {"jsonrpc": jsonrpc, "error": result, "id": req_id}
            await _push_to_session(session_id, response)
            return JSONResponse(content={"jsonrpc": jsonrpc, "result": {}, "id": req_id})

        response = {"jsonrpc": jsonrpc, "result": result, "id": req_id}
    except Exception as e:
        logger.error(f"MCP error: {e}", exc_info=True)
        response = {"jsonrpc": jsonrpc, "error": _make_error(-32603, "Internal error"), "id": req_id}

    # 把响应推到 SSE 流
    await _push_to_session(session_id, response)

    # 同时返回 HTTP 202 Accepted
    return JSONResponse(content={"jsonrpc": jsonrpc, "result": {}, "id": req_id}, status_code=202)


async def _push_to_session(session_id: str, message: dict):
    """将消息推送到对应的 SSE 会话"""
    q = _sessions.get(session_id)
    if q:
        await q.put(message)
    else:
        logger.warning(f"MCP session not found: {session_id}")


# ═══════════════════════════════════════════════════════════
# JSON-RPC 方法处理
# ═══════════════════════════════════════════════════════════

def _handle_initialize(params: dict) -> dict:
    """处理 initialize 请求"""
    return {
        "protocolVersion": "2024-11-05",
        "capabilities": CAPABILITIES,
        "serverInfo": SERVER_INFO,
    }


def _handle_list_tools() -> dict:
    """处理 tools/list 请求"""
    return {"tools": TOOLS}


async def _handle_call_tool(params: dict) -> dict:
    """处理 tools/call 请求"""
    tool_name = params.get("name", "")
    args = params.get("arguments", {})

    if tool_name == "multi_agent_run":
        return await _run_multi_agent(args)
    elif tool_name == "smart_route":
        return await _run_smart_route(args)
    else:
        return {"content": [{"type": "text", "text": f"未知工具: {tool_name}"}], "isError": True}


async def _run_multi_agent(args: dict) -> dict:
    """执行多 Agent 编排"""
    logger.info(f"multi_agent_run args: {json.dumps(args, ensure_ascii=False, default=str)[:500]}")

    query = str(args.get("query", "") or "")
    if not query.strip():
        return {"content": [{"type": "text", "text": "请提供用户消息"}], "isError": True}

    state = {
        "messages": [HumanMessage(content=query)],
        "paper_id": str(args.get("paper_id", "") or ""),
        "machine_id": str(args.get("machine_id", "") or ""),
        "user_id": str(args.get("user_id", "") or ""),
        "site_id": str(args.get("site_id", "") or ""),
        "user_memory": str(args.get("user_memory", "") or ""),
    }

    try:
        result = await compiled_graph.ainvoke(state)
        answer = result.get("response", "抱歉，处理失败了")
    except Exception as e:
        logger.error(f"Graph invoke error: {e}", exc_info=True)
        answer = "系统开小差了，你去前台问一下吧"
        return {"content": [{"type": "text", "text": str(answer)}]}

    # ── 持久化会话状态 ──
    try:
        await save_session(hashlib.sha256(query.encode()).hexdigest()[:24], result)  # MCP 路径用 query hash 做 conversation_id
    except Exception:
        pass

    # ── 持久化对话消息（MCP 路径也要存）──
    paper_id = result.get("paper_id", "")
    session_id = result.get("session_id")
    intent = result.get("intent", "")
    if paper_id and session_id:
        try:
            from conversation_store import save_message
            tools_used = [tr["tool"] for tr in result.get("tool_results", []) if tr.get("tool")]
            await save_message(session_id, paper_id, "human", query, intent=intent)
            await save_message(session_id, paper_id, "ai", answer, intent=intent, tools_called=tools_used)
        except Exception as e:
            logger.warning(f"MCP 消息持久化失败: {e}")

    return {"content": [{"type": "text", "text": str(answer)}]}


async def _run_smart_route(args: dict) -> dict:
    """执行意图分析"""
    query = args.get("query", "")
    state: dict[str, Any] = {"messages": [HumanMessage(content=query)]}

    intake_result = await intake_node(state)
    state.update(intake_result)
    router_result = await router_node(state)
    state.update(router_result)

    result = {
        "intent": state.get("intent", "unknown"),
        "confidence": state.get("confidence", 0),
        "is_multi": state.get("intent") == "multi",
        "paper_id": state.get("paper_id", ""),
        "machine_id": state.get("machine_id", ""),
    }

    return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}], "isError": False}


def _make_error(code: int, message: str) -> dict:
    return {"code": code, "message": message}
