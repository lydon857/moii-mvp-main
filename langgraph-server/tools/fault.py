"""运维域工具 — 机器状态、报障、重启"""

from config import MAINTENANCE_API_URL
from tools.registry import register_tool


@register_tool(
    "fault.status",
    description="查询机器运行状态（在线/CPU/内存/IP）",
    required_args=["machine_id"],
)
async def machine_status(args: dict, client) -> dict:
    resp = await client.get(f"{MAINTENANCE_API_URL}/api/machine/{args['machine_id']}")
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "fault.report",
    description="报告机器故障，返回工单号",
    required_args=["machine_id", "reason"],
)
async def fault_report(args: dict, client) -> dict:
    resp = await client.post(
        f"{MAINTENANCE_API_URL}/api/machine/{args['machine_id']}/report",
        json={"reason": args["reason"]},
    )
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "fault.restart",
    description="远程重启机器",
    required_args=["machine_id"],
)
async def machine_restart(args: dict, client) -> dict:
    resp = await client.post(f"{MAINTENANCE_API_URL}/api/machine/{args['machine_id']}/restart")
    resp.raise_for_status()
    return resp.json()
