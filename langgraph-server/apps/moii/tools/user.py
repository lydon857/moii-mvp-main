"""用户域工具 — 身份解析、画像初始化"""

import re

from core.config import MEMORY_API_URL, USER_API_URL
from apps.moii.tools.http_helper import request_upstream
from engine.tool_registry import register_tool, BusinessError


@register_tool(
    "user.init",
    description="用户初始化：创建/更新用户画像+创建会话，返回 user_memory 和 session_id",
    required_args=["paper_id"],
    optional_args=["user_name", "site_id", "store_name", "machine_id", "account_level", "area_name", "sex"],
    retries=0,  # 副作用 POST（创建会话）：避免重复
)
async def user_init(args: dict, client) -> dict:
    body = {"paper_id": args["paper_id"]}
    for k in ("user_name", "store_name", "machine_id", "account_level", "area_name", "sex"):
        if k in args:
            body[k] = args[k]
    # 下游 mock-api-memory /api/user/init 契约仍用 store_id，桥接保留
    if "site_id" in args:
        body["store_id"] = args["site_id"]
    return await request_upstream(client, "POST", MEMORY_API_URL, "/api/user/init", json=body)


@register_tool(
    "user.info",
    description="根据客户机ID查询当前上机用户信息（姓名、会员ID、等级、区域）",
    required_args=["client_id"],
    retries=2,
)
async def user_info(args: dict, client) -> dict:
    cid = args['client_id']
    if not re.fullmatch(r'(?:PC|VIP)\d{1,5}', cid, re.IGNORECASE):
        raise BusinessError("机器号格式不对", tool_name="user.info")
    return await request_upstream(
        client, "GET", USER_API_URL, f"/api/client-user/{cid.upper()}",
    )
