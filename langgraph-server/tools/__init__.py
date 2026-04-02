"""
8PClaw — 统一工具框架
借鉴 Claude Code 的 buildTool() 模式：
- 每个工具用 @register_tool 装饰器注册
- 统一的 验证 → 重试 → 执行 → 错误处理 生命周期
- 按域拆分文件，自动发现
"""

from tools.registry import (
    register_tool,
    execute_tool,
    get_tool,
    list_tools,
    TOOL_REGISTRY,
    close_client,
)

# 导入各域工具，触发 @register_tool 装饰器注册
import tools.billing
import tools.user
import tools.fault
import tools.food
import tools.rag
import tools.memory
