"""记忆域工具 — 画像读取、行为记录"""

import json

from config import MEMORY_API_URL
from tools.registry import register_tool


@register_tool(
    "memory.get",
    description="获取用户画像和最近行为摘要",
    required_args=["user_id"],
    optional_args=["days"],
)
async def memory_get(args: dict, client) -> dict:
    paper_id = args.get("user_id") or args.get("paper_id", "")
    resp = await client.get(f"{MEMORY_API_URL}/api/user/{paper_id}")
    resp.raise_for_status()
    return resp.json()


@register_tool(
    "memory.save_action",
    description="记录用户行为事件",
    required_args=["user_id", "action_type"],
    optional_args=["site_id", "session_id", "content", "text_content"],
)
async def memory_save_action(args: dict, client) -> dict:
    paper_id = args.get("user_id") or args.get("paper_id", "")
    body = {"action_type": args["action_type"]}

    # site_id → store_id for DB backward compat
    if "site_id" in args:
        body["store_id"] = args["site_id"]

    for k in ("session_id", "text_content"):
        if k in args:
            body[k] = args[k]

    # content 可能是 JSON 字符串，需要解析成 dict
    if "content" in args:
        c = args["content"]
        if isinstance(c, str):
            try:
                c = json.loads(c)
            except (json.JSONDecodeError, ValueError):
                c = {"raw": c}
        body["content"] = c

    resp = await client.post(f"{MEMORY_API_URL}/api/user/{paper_id}/action", json=body)
    resp.raise_for_status()
    return resp.json()
