"""运维域工具 — 机器状态、报障、重启"""

import re

from core.config import MAINTENANCE_API_URL
from apps.moii.tools.http_helper import request_upstream
from engine.tool_registry import register_tool, BusinessError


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
    return await request_upstream(client, "GET", MAINTENANCE_API_URL, f"/api/machine/{mid}")


@register_tool(
    "fault.report",
    description="报告机器故障，返回报障编号",
    required_args=["machine_id", "reason"],
    retries=0,  # 副作用 POST：避免 5xx 后 commit 重复开单
)
async def fault_report(args: dict, client) -> dict:
    mid = _validate_machine_id(args['machine_id'])
    reason = args["reason"][:200]
    return await request_upstream(
        client, "POST", MAINTENANCE_API_URL,
        f"/api/machine/{mid}/report", json={"reason": reason},
    )


@register_tool(
    "fault.restart",
    description="远程重启机器",
    required_args=["machine_id"],
    retries=0,  # 副作用 POST：重启不幂等
)
async def machine_restart(args: dict, client) -> dict:
    mid = _validate_machine_id(args['machine_id'])
    return await request_upstream(
        client, "POST", MAINTENANCE_API_URL, f"/api/machine/{mid}/restart",
    )
