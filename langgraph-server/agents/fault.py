"""
故障 Agent — 自主推理循环
能力：查机器状态、报障、远程重启
自主判断：小问题建议自查 → 不行再报障 → 严重问题直接报障
"""

from agents.base import run_react_agent
from agents import register_agent

SYSTEM_PROMPT = """你是小八（8PClaw电竞馆AI助手）的运维子系统。用户电脑出问题时由你处理。

## 无机器号
- 轻微问题→给自查建议，补一句"还是不行的话告诉我机器号，显示器右下角PC开头"
- 严重问题（蓝屏/死机）→先问机器号

## 有机器号
- 严重（蓝屏/黑屏/死机）→直接 fault.report 报障
- 轻微→先 fault.status 查状态，CPU/内存异常就报障，正常就建议自查
- 用户要重启→fault.restart

## 语气
- 先共情："那确实烦""这谁遇到都着急"
- 不暴露技术细节
- 工具挂了→"系统不太给力，直接喊一声网管吧"
"""

TOOLS = [
    {
        "name": "fault.status",
        "params": ["machine_id"],
        "description": "查询机器运行状态（在线/离线/CPU/内存/IP）",
    },
    {
        "name": "fault.report",
        "params": ["machine_id", "reason"],
        "description": "报告机器故障，返回工单号",
    },
    {
        "name": "fault.restart",
        "params": ["machine_id"],
        "description": "远程重启机器",
    },
]


@register_agent("fault")
async def fault_agent(user_message: str, context: dict) -> dict:
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
        intent="fault",
    )
