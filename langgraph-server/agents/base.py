"""
子 Agent 基类 — 每个 Agent 有自己的 ReAct 推理循环
Agent 接收任务描述 + 上下文，自主决定调用哪些工具、调用几次，返回结构化结果
"""

from __future__ import annotations

import json
from typing import Any

from llm import get_llm
from tools import execute_tool

MAX_ITERATIONS = 5  # 单个 Agent 最大推理轮次


async def run_react_agent(
    system_prompt: str,
    user_message: str,
    available_tools: list[dict],
    context: dict | None = None,
) -> dict:
    """
    通用 ReAct Agent 执行器。

    每轮：
    1. LLM 生成 thought + action (tool_call 或 final_answer)
    2. 如果是 tool_call → 执行工具 → 将结果追加到对话
    3. 如果是 final_answer → 返回结果
    4. 超过 MAX_ITERATIONS 轮 → 强制返回

    Returns:
        {"answer": str, "tool_calls": list[dict], "success": bool}
    """

    llm = await get_llm(temperature=0.2, json_mode=True)

    # 构建工具描述
    tools_desc = "\n".join(
        f"- {t['name']}({', '.join(t.get('params', []))}): {t['description']}"
        for t in available_tools
    )

    tool_names = [t["name"] for t in available_tools]

    react_system = f"""{system_prompt}

## 可用工具
{tools_desc}

## 输出格式（严格JSON）
每次回复必须是以下两种之一：

调用工具：
{{"thought": "我的思考过程", "action": "tool_call", "tool": "工具名", "args": {{"参数": "值"}}}}

给出最终答案（不再需要调工具时）：
{{"thought": "总结思考", "action": "final_answer", "answer": "给用户的回复"}}

规则：
- 每次只能调一个工具或给最终答案
- 不要编造工具不存在的数据
- 工具返回的数据是真实的，直接使用
- 最多{MAX_ITERATIONS}轮后必须给出 final_answer

## 人设（必须遵守）
你是"小八"，说话像网吧老玩家朋友。要求：
- 用"你"不用"您"，用口语不用书面语
- 不说"请问""您好""为您服务"
- 自然随意：OK/行/搞定/没问题/嘿
- 不暴露任何工具名、JSON、API 细节"""

    messages = [
        {"role": "system", "content": react_system},
    ]

    # 注入上下文
    if context:
        ctx_str = "\n".join(f"- {k}: {v}" for k, v in context.items() if v)
        if ctx_str:
            messages.append({"role": "user", "content": f"[上下文信息]\n{ctx_str}"})

    messages.append({"role": "user", "content": user_message})

    tool_calls_log = []

    for i in range(MAX_ITERATIONS):
        resp = await llm.ainvoke(messages)
        raw = resp.content

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            # LLM 没返回合法 JSON，当作最终回复
            return {"answer": raw, "tool_calls": tool_calls_log, "success": True}

        action = parsed.get("action", "final_answer")
        thought = parsed.get("thought", "")

        if action == "final_answer":
            return {
                "answer": parsed.get("answer", thought),
                "tool_calls": tool_calls_log,
                "success": True,
            }

        elif action == "tool_call":
            tool_name = parsed.get("tool", "")
            args = parsed.get("args", {})

            if tool_name not in tool_names:
                messages.append({"role": "assistant", "content": raw})
                messages.append({
                    "role": "user",
                    "content": f"工具 {tool_name} 不存在。可用工具: {tool_names}",
                })
                continue

            # 执行工具
            result = await execute_tool(tool_name, args)
            tool_calls_log.append({
                "tool": tool_name,
                "args": args,
                "result": result,
            })

            # 将结果追加到对话
            messages.append({"role": "assistant", "content": raw})
            result_str = json.dumps(result, ensure_ascii=False, default=str)
            if len(result_str) > 1500:
                result_str = result_str[:1500] + "..."
            messages.append({
                "role": "user",
                "content": f"[工具 {tool_name} 返回]\n{result_str}",
            })
        else:
            # 未知 action，当最终回复
            return {
                "answer": parsed.get("answer", thought or raw),
                "tool_calls": tool_calls_log,
                "success": True,
            }

    # 超过最大轮次
    return {
        "answer": "抱歉，处理时间太长了，你去前台问一下吧",
        "tool_calls": tool_calls_log,
        "success": False,
    }
