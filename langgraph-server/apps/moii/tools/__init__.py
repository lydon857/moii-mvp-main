"""
MOII -- 面客 Agent 工具注册
导入各域工具，触发 @register_tool 装饰器注册
"""

from engine.tool_registry import (
    register_tool,
    execute_tool,
    get_tool,
    list_tools,
    TOOL_REGISTRY,
    close_client,
)

# 导入各域工具，触发 @register_tool 装饰器注册
import apps.moii.tools.billing
import apps.moii.tools.user
import apps.moii.tools.fault
import apps.moii.tools.food
import apps.moii.tools.rag
import apps.moii.tools.memory_tool
