"""运维域工具 — 机器状态、报障、重启"""

import re

from config import MAINTENANCE_API_URL
from tools.registry import register_tool, BusinessError


def _validate_machine_id(mid: str) -> str:
    """验证 machine_id 格式，防路径注入"""
    if not re.fullmatch(r'(?:PC|VIP)\d{1,5}', mid, re.IGNORECASE):
        raise BusinessError(f"机器号格式不对，应该是PC或VIP开头+数字，如PC017", tool_name="fault")
    return mid.upper()


@register_tool(
    "fault.status",
    description="查询机器运行状态（在线/CPU/内存/IP）",
    required_args=["machine_id"],
)
async def machine_status(args: dict, client) -> dict:
    mid = _validate_machine_id(args['machine_id'])
    resp = await client.get(f"{MAINTENANCE_API_URL}/api/machine/{mid}")
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "fault.report",
    description="报告机器故障，返回工单号",
    required_args=["machine_id", "reason"],
)
async def fault_report(args: dict, client) -> dict:
    mid = _validate_machine_id(args['machine_id'])
    reason = args["reason"][:200]  # 限制报障描述长度
    resp = await client.post(
        f"{MAINTENANCE_API_URL}/api/machine/{mid}/report",
        json={"reason": reason},
    )
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "fault.restart",
    description="远程重启机器",
    required_args=["machine_id"],
)
async def machine_restart(args: dict, client) -> dict:
    mid = _validate_machine_id(args['machine_id'])
    resp = await client.post(f"{MAINTENANCE_API_URL}/api/machine/{mid}/restart")
    resp.raise_for_status()
    return resp.json()
