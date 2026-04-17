# DEPRECATED: v8.0 遗留代码，v8.1 不再使用。保留供参考，后续可删除。
"""
executor 节点 — 执行计划中的每一步工具调用
支持同 step 编号的步骤并行执行（asyncio.gather）
"""

from __future__ import annotations

import asyncio
from collections import defaultdict

from core.state import AgentState, ToolResult
from engine.tool_registry import execute_tool


async def executor_node(state: AgentState) -> dict:
    plan = state.get("plan", [])
    if not plan:
        return {"tool_results": []}

    # 按 step 编号分组（同编号可并行）
    step_groups: dict[int, list[dict]] = defaultdict(list)
    for p in plan:
        step_num = p.get("step", 1)
        step_groups[step_num].append(p)

    all_results: list[ToolResult] = []

    # 按 step 编号顺序执行
    for step_num in sorted(step_groups.keys()):
        group = step_groups[step_num]

        # 同组内并行执行
        tasks = []
        for p in group:
            tool_name = p.get("tool", "")
            args = p.get("args", {})
            tasks.append(_execute_one(step_num, tool_name, args))

        results = await asyncio.gather(*tasks, return_exceptions=True)

        for r in results:
            if isinstance(r, Exception):
                all_results.append(ToolResult(
                    step=step_num,
                    tool="unknown",
                    success=False,
                    error=str(r),
                ))
            else:
                all_results.append(r)

    return {"tool_results": all_results}


async def _execute_one(step: int, tool_name: str, args: dict) -> ToolResult:
    result = await execute_tool(tool_name, args)
    return ToolResult(
        step=step,
        tool=tool_name,
        success=result.get("success", False),
        data=result.get("data", {}),
        error=result.get("error", ""),
    )
