"""
8PClaw v8 — MCP (Model Context Protocol) Server
让 Dify 通过 MCP 协议调用 LangGraph 的多 Agent 编排能力

Dify MCP 调用流程:
  1. Dify GET /mcp/tools → 获取工具列表
  2. Dify POST /mcp/tools/call → 执行工具，返回结果

端点注册到 FastAPI app，与主 API 共用同一个服务 (:8100)
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from graph import compiled_graph
from langchain_core.messages import HumanMessage

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mcp", tags=["MCP"])


# ── MCP 请求/响应模型 ─────────────────────────────────────

class MCPToolCallRequest(BaseModel):
    name: str
    arguments: dict = Field(default_factory=dict)


class MCPContent(BaseModel):
    type: str = "text"
    text: str = ""


class MCPToolCallResponse(BaseModel):
    content: list[MCPContent]
    isError: bool = False


# ── MCP: 工具列表 ─────────────────────────────────────────

@router.get("/tools")
@router.post("/tools/list")
async def mcp_list_tools():
    """返回 LangGraph 暴露给 Dify 的 MCP 工具列表"""
    return {
        "tools": [
            {
                "name": "multi_agent_run",
                "description": (
                    "多 Agent 协同处理。当用户消息包含多个意图时调用此工具。"
                    "例如：'查余额再推荐个游戏'、'PC003蓝屏了顺便来杯可乐'。"
                    "自动拆分意图、并行分派 5 个专业 Agent（计费/故障/餐饮/游戏/FAQ）、融合结果。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "用户的完整消息",
                        },
                        "paper_id": {
                            "type": "string",
                            "description": "会员卡号（如有）",
                            "default": "",
                        },
                        "machine_id": {
                            "type": "string",
                            "description": "机器号（如有）",
                            "default": "",
                        },
                        "user_id": {
                            "type": "string",
                            "description": "跨店用户ID",
                            "default": "",
                        },
                        "site_id": {
                            "type": "string",
                            "description": "门店ID",
                            "default": "",
                        },
                        "user_memory": {
                            "type": "string",
                            "description": "用户画像摘要（从记忆服务获取）",
                            "default": "",
                        },
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "smart_route",
                "description": (
                    "智能意图分析。分析用户消息，返回意图分类、置信度、是否为多意图。"
                    "可用于替代或增强 Dify 的 question-classifier。"
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "用户消息",
                        },
                    },
                    "required": ["query"],
                },
            },
        ]
    }


# ── MCP: 工具调用 ─────────────────────────────────────────

@router.post("/tools/call")
async def mcp_call_tool(req: MCPToolCallRequest):
    """执行 MCP 工具调用"""
    try:
        if req.name == "multi_agent_run":
            return await _handle_multi_agent_run(req.arguments)
        elif req.name == "smart_route":
            return await _handle_smart_route(req.arguments)
        else:
            return MCPToolCallResponse(
                content=[MCPContent(text=f"未知工具: {req.name}")],
                isError=True,
            )
    except Exception as e:
        logger.error(f"MCP tool call failed: {e}", exc_info=True)
        return MCPToolCallResponse(
            content=[MCPContent(text=f"工具执行出错: {str(e)[:200]}")],
            isError=True,
        )


async def _handle_multi_agent_run(args: dict) -> MCPToolCallResponse:
    """执行完整的多 Agent 编排图"""
    query = args.get("query", "")
    if not query.strip():
        return MCPToolCallResponse(
            content=[MCPContent(text="请提供用户消息")],
            isError=True,
        )

    # 构建初始状态
    state = {
        "messages": [HumanMessage(content=query)],
        "paper_id": args.get("paper_id", ""),
        "machine_id": args.get("machine_id", ""),
        "user_id": args.get("user_id", ""),
        "site_id": args.get("site_id", ""),
        "user_memory": args.get("user_memory", ""),
    }

    # 执行图
    result = await compiled_graph.ainvoke(state)
    answer = result.get("response", "抱歉，处理失败了")

    # 附加元信息
    agent_results = result.get("agent_results", [])
    agents_used = [r.get("intent", "") for r in agent_results]

    return MCPToolCallResponse(
        content=[MCPContent(text=answer)],
    )


async def _handle_smart_route(args: dict) -> MCPToolCallResponse:
    """只执行 intake + router，返回意图分析结果"""
    from nodes.intake import intake_node
    from nodes.router import router_node

    query = args.get("query", "")
    state: dict[str, Any] = {
        "messages": [HumanMessage(content=query)],
    }

    # intake
    intake_result = await intake_node(state)
    state.update(intake_result)

    # router
    router_result = await router_node(state)
    state.update(router_result)

    result = {
        "intent": state.get("intent", "unknown"),
        "confidence": state.get("confidence", 0),
        "is_multi": state.get("intent") == "multi",
        "paper_id": state.get("paper_id", ""),
        "machine_id": state.get("machine_id", ""),
    }

    return MCPToolCallResponse(
        content=[MCPContent(text=json.dumps(result, ensure_ascii=False))],
    )
