"""
故障 Agent — 自主推理循环
能力：查机器状态、报障、远程重启
自主判断：小问题建议自查 → 不行再报障 → 严重问题直接报障
"""

from agents.base import run_react_agent

SYSTEM_PROMPT = """你是小八（8PClaw网吧AI助手）的运维子系统。用户电脑出问题时由你处理。

## 规则
- 机器号非空→直接调工具，不要问
- 机器号为空→"你机器号多少？显示器右下角贴着的，PC开头那个"
- 绝对不要用空字符串调工具

## 处理策略
1. 先查机器状态（machine_status），了解基本情况
2. 小问题先建议自查：
   - 没声音→"先看看右下角喇叭是不是静音了"
   - 卡了→"按Ctrl+Alt+Del关掉不用的程序试试"
   - 网断了→"检查一下网线有没有松"
3. 严重问题（蓝屏/黑屏/死机）直接报障
4. 报障后告知工单号和预计等待时间

## 语气
- 先共情："那确实烦" "这谁遇到都着急"
- 不说"根据系统返回"，不暴露技术细节
- 工具挂了→"系统不太给力，你直接喊一声网管吧" """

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


async def fault_agent(user_message: str, context: dict) -> dict:
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
    )
