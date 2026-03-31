"""
intake 节点 — 上下文补全
1. 从消息文本提取 card_id / machine_id
2. 合并输入参数与已有状态（跨轮次保持）
3. 拉取用户画像 (user_memory)
"""

from __future__ import annotations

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
    ctx_match = re.search(r"\[上下文:\s*(.+?)\]", last_msg)
    if ctx_match:
        ctx_str = ctx_match.group(1)
        for pair in ctx_str.split(","):
            pair = pair.strip()
            if "=" in pair:
                k, v = pair.split("=", 1)
                k, v = k.strip(), v.strip()
                if k in ("card_id", "machine_id", "user_id", "store_id", "user_memory") and v:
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

    # ── 拉取用户画像 ──
    user_id = updates.get("user_id", state.get("user_id", ""))
    user_memory = updates.get("user_memory", state.get("user_memory", ""))
    if user_id and not user_memory:
        result = await execute_tool("memory.get", {"user_id": user_id})
        if result["success"]:
            summary = result["data"].get("summary", "")
            if summary:
                updates["user_memory"] = summary

    return updates
