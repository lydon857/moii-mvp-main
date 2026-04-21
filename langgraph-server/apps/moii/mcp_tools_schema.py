"""MCP 工具 schema 共享定义。

供 mcp_server.py（REST）和 mcp_sse.py（标准 MCP SSE）共用，
避免两边独立维护导致字段漂移。
"""

from __future__ import annotations


MULTI_AGENT_RUN_TOOL = {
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
            "site_id": {
                "type": "string",
                "description": "门店 ID（多店隔离，强烈推荐传入）",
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
}


SMART_ROUTE_TOOL = {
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
}


MCP_TOOLS: list[dict] = [MULTI_AGENT_RUN_TOOL, SMART_ROUTE_TOOL]
