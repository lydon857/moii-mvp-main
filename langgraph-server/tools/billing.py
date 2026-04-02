"""计费域工具 — 余额、消费流水、套餐、上机状态"""

from config import BILLING_API_URL
from tools.registry import register_tool, UpstreamError


@register_tool(
    "billing.balance",
    description="查询会员余额（总余额/网费/奖励/预计剩余时长）",
    required_args=["paper_id"],
    retries=1,
)
async def balance_query(args: dict, client) -> dict:
    resp = await client.post(f"{BILLING_API_URL}/api/balance", json={"paper_id": args["paper_id"]})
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
    body = {"paper_id": args["paper_id"]}
    if "limit" in args:
        body["limit"] = args["limit"]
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
    resp = await client.post(f"{BILLING_API_URL}/api/package", json={"paper_id": args["paper_id"]})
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
    client_id = args.get("client_id") or args.get("machine_id", "")
    resp = await client.get(f"{USER_API_URL}/api/client-user/{client_id}")
    resp.raise_for_status()
    return resp.json()
