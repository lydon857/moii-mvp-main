"""计费域工具 — 余额、消费流水、套餐、上机状态"""

import re

from config import BILLING_API_URL
from tools.registry import register_tool, UpstreamError, BusinessError


def _validate_paper_id(pid: str) -> str:
    """验证 paper_id 格式，防注入"""
    if not re.fullmatch(r'[A-Za-z0-9\-_]{4,80}', pid):
        raise BusinessError("卡号格式不对，检查一下卡号再试", tool_name="billing")
    return pid


def _validate_client_id(cid: str) -> str:
    """验证 client_id（即 machine_id）格式"""
    if not re.fullmatch(r'(?:PC|VIP)\d{1,5}', cid, re.IGNORECASE):
        raise BusinessError("机器号格式不对，应该是PC或VIP开头+数字", tool_name="billing")
    return cid.upper()


@register_tool(
    "billing.balance",
    description="查询会员余额（总余额/网费/奖励/预计剩余时长）",
    required_args=["paper_id"],
    retries=1,
)
async def balance_query(args: dict, client) -> dict:
    pid = _validate_paper_id(args["paper_id"])
    resp = await client.post(f"{BILLING_API_URL}/api/balance", json={"paper_id": pid})
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "billing.consume",
    description="查询消费流水（真实8圈接口，金额已转元）",
    required_args=["paper_id"],
    optional_args=["days", "limit"],
    retries=1,
)
async def consume_query(args: dict, client) -> dict:
    pid = _validate_paper_id(args["paper_id"])
    body = {"paper_id": pid}
    if "limit" in args:
        body["limit"] = min(int(args["limit"]), 50)  # 限制最大查询条数
    resp = await client.post(f"{BILLING_API_URL}/api/consume", json=body)
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "billing.package",
    description="查询套餐列表（真实8圈接口，金额已转元）",
    required_args=["paper_id"],
    retries=1,
)
async def package_query(args: dict, client) -> dict:
    pid = _validate_paper_id(args["paper_id"])
    resp = await client.post(f"{BILLING_API_URL}/api/package", json={"paper_id": pid})
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "billing.session",
    description="根据客户机ID查询当前上机用户信息（姓名、会员ID、等级、区域、在线状态）",
    required_args=["client_id"],
    retries=1,
)
async def session_query(args: dict, client) -> dict:
    from config import USER_API_URL
    client_id = _validate_client_id(args.get("client_id") or args.get("machine_id", ""))
    resp = await client.get(f"{USER_API_URL}/api/client-user/{client_id}")
    resp.raise_for_status()
    return resp.json()
