"""
intake 节点 — 上下文补全 + 用户身份解析 + 画像加载
1. 从消息文本提取 card_id / machine_id
2. 合并输入参数与已有状态（跨轮次保持）
3. 通过 client_id → queryClientUser → 获取 paper_id + 用户基本信息
4. 调用 user.init → 创建/更新用户画像 + 创建会话 → 返回 user_memory
"""

from __future__ import annotations

import asyncio
import re

from langchain_core.messages import HumanMessage

from state import AgentState
from tools import execute_tool


async def intake_node(state: AgentState) -> dict:
    updates: dict = {}

    # ── 从最后一条用户消息提取信息 ──
    last_msg = ""
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            last_msg = msg.content
            break

    # ── 从 [上下文: ...] 标记中解析（Dify Code 节点注入的） ──
    # 安全: 对每个值做格式校验，防止通过消息注入恶意上下文
    _CTX_VALIDATORS = {
        "card_id": re.compile(r'^[A-Za-z0-9\-_]{4,80}$'),
        "machine_id": re.compile(r'^(?:PC|VIP)\d{1,5}$', re.IGNORECASE),
        "user_id": re.compile(r'^[A-Za-z0-9\-_]{4,80}$'),
        "site_id": re.compile(r'^[A-Za-z0-9\-_]{1,40}$'),
        "store_id": re.compile(r'^[A-Za-z0-9\-_]{1,40}$'),
    }
    ctx_match = re.search(r"\[上下文:\s*(.+?)\]", last_msg)
    if ctx_match:
        ctx_str = ctx_match.group(1)
        for pair in ctx_str.split(","):
            pair = pair.strip()
            if "=" in pair:
                k, v = pair.split("=", 1)
                k, v = k.strip(), v.strip()
                if k == "user_memory":
                    # user_memory 不从消息文本注入，只从数据库加载
                    continue
                if k in _CTX_VALIDATORS and v:
                    if not _CTX_VALIDATORS[k].match(v):
                        continue  # 格式不合法，跳过
                    # normalize store_id → site_id
                    if k == "store_id":
                        k = "site_id"
                    updates[k] = v

    # 提取 card_id（CARD + 数字，从消息文本或已有状态）
    card_id = updates.get("card_id", state.get("card_id", ""))
    m = re.search(r"(CARD\d+)", last_msg, re.IGNORECASE)
    if m:
        card_id = m.group(1).upper()
    if card_id:
        updates["card_id"] = card_id

    # 提取 machine_id（PC + 数字 或 VIP + 数字）
    machine_id = updates.get("machine_id", state.get("machine_id", ""))
    m2 = re.search(r"((?:PC|VIP)\d+)", last_msg, re.IGNORECASE)
    if m2:
        machine_id = m2.group(1).upper()
    if machine_id:
        updates["machine_id"] = machine_id

    # ── 通过 client_id 自动解析用户身份（8圈 queryClientUser）──
    # 只在有 machine_id 但没有 card_id 时触发（首轮会话）
    user_info = None
    if machine_id and not card_id:
        try:
            result = await asyncio.wait_for(
                execute_tool("user.info", {"client_id": machine_id}),
                timeout=3.0,  # 最多等 3 秒
            )
            if result["success"] and result["data"].get("online"):
                user_info = result["data"]
                if user_info.get("paper_id"):
                    updates["card_id"] = user_info["paper_id"]
                    card_id = user_info["paper_id"]
        except asyncio.TimeoutError:
            pass  # 超时不阻塞，用户后续可提供卡号

    # ── 画像初始化 + 记忆加载（并行）──
    site_id = updates.get("site_id", state.get("site_id", ""))
    session_id = state.get("session_id")

    if card_id and not session_id:
        init_args = {"paper_id": card_id, "site_id": site_id}
        if user_info:
            init_args["user_name"] = user_info.get("real_name", "")
            init_args["account_level"] = user_info.get("account_level", 0)
            init_args["area_name"] = user_info.get("area_name", "")
            init_args["sex"] = 1 if user_info.get("gender") == "男" else (2 if user_info.get("gender") == "女" else 0)

        init_result = await execute_tool("user.init", init_args)
        if init_result["success"]:
            init_data = init_result["data"]
            updates["user_memory"] = init_data.get("summary", "")
            updates["session_id"] = init_data.get("session_id")
            updates["user_id"] = card_id
            if init_data.get("user_name"):
                updates["user_name"] = init_data["user_name"]
    elif card_id and not state.get("user_memory"):
        # 有 card_id 有 session_id 但没 user_memory → 加载画像
        result = await execute_tool("memory.get", {"user_id": card_id})
        if result["success"]:
            summary = result["data"].get("summary", "")
            if summary:
                updates["user_memory"] = summary

    # ── 身份未知提示：没有 machine_id 也没有 card_id ──
    final_card = updates.get("card_id", state.get("card_id", ""))
    final_machine = updates.get("machine_id", state.get("machine_id", ""))
    if not final_card and not final_machine:
        updates["user_memory"] = "身份未知，用户未提供机器号和卡号。需要查余额/消费等操作时，引导用户说一下机器号（显示器右下角贴着，如PC017）"

    return updates
