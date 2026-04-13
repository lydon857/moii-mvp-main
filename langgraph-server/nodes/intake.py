"""
intake 节点 — 上下文补全 + 用户身份解析 + 画像加载

身份信任链：
  客户端 inputs.machine_id（可信） → queryClientUser → paper_id
  用户消息文本中的 machine_id / paper_id → 不可信，忽略

规则：
  - machine_id 只从 inputs（客户端绑定）或 [上下文:]（服务端注入）获取
  - paper_id 只从 queryClientUser 自动解析获取
  - 用户消息中提到的其他机器号/卡号不作为身份依据
"""

from __future__ import annotations

import asyncio
import logging
import re


from state import AgentState, get_last_user_message
from tools import execute_tool

logger = logging.getLogger("intake")


async def intake_node(state: AgentState) -> dict:
    updates: dict = {}

    # ── 从最后一条用户消息提取信息 ──
    last_msg = get_last_user_message(state)

    # ── 从 [上下文: ...] 标记中解析（Dify Code 节点 / 服务端注入） ──
    # 安全: 对每个值做格式校验，防止通过消息注入恶意上下文
    _CTX_VALIDATORS = {
        "paper_id": re.compile(r'^[A-Za-z0-9\-_]{4,80}$'),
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
                    continue
                if k in _CTX_VALIDATORS and v:
                    if not _CTX_VALIDATORS[k].match(v):
                        continue
                    if k == "store_id":
                        k = "site_id"
                    updates[k] = v

    # ── 身份来源：只信任 inputs（客户端绑定）和 prior（持久化状态）──
    # 不从用户消息文本提取 machine_id / paper_id，防止越权查询
    machine_id = updates.get("machine_id", state.get("machine_id", ""))
    paper_id = updates.get("paper_id", state.get("paper_id", ""))

    # ── 通过 client_id 自动解析用户身份（8圈 queryClientUser）──
    # 只在有 machine_id 但没有 paper_id 时触发（首轮会话）
    user_info = None
    if machine_id and not paper_id:
        try:
            result = await asyncio.wait_for(
                execute_tool("user.info", {"client_id": machine_id}),
                timeout=3.0,  # 最多等 3 秒
            )
            if result["success"] and result["data"].get("online"):
                user_info = result["data"]
                if user_info.get("paper_id"):
                    updates["paper_id"] = user_info["paper_id"]
                    paper_id = user_info["paper_id"]
        except asyncio.TimeoutError:
            pass  # 超时不阻塞，用户后续可提供卡号

    # ── 画像初始化 + 记忆加载（并行）──
    site_id = updates.get("site_id", state.get("site_id", ""))
    session_id = state.get("session_id")

    if paper_id and not session_id:
        init_args = {"paper_id": paper_id, "site_id": site_id, "machine_id": machine_id}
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
            updates["user_id"] = paper_id
            if init_data.get("user_name"):
                updates["user_name"] = init_data["user_name"]
            # 从 memory_facts 补充画像（user.init 可能没有新记忆数据）
            mem_result = await execute_tool("memory.get", {"user_id": paper_id})
            if mem_result["success"]:
                mem_data = mem_result["data"]
                mem_text = mem_data.get("profile") or ""
                if not mem_text and mem_data.get("facts"):
                    mem_text = _facts_to_summary(mem_data["facts"])
                if mem_text:
                    old = updates.get("user_memory", "")
                    updates["user_memory"] = f"{old}；{mem_text}" if old else mem_text
    elif paper_id and not state.get("user_memory"):
        # 有 paper_id 有 session_id 但没 user_memory → 从 memory_facts/profiles 加载
        result = await execute_tool("memory.get", {"user_id": paper_id})
        if result["success"]:
            data = result["data"]
            # 优先用 LLM 生成的画像文本
            profile_text = data.get("profile") or ""
            if not profile_text and data.get("facts"):
                # 画像还没生成，从 facts 临时拼接
                profile_text = _facts_to_summary(data["facts"])
            if profile_text:
                updates["user_memory"] = profile_text

    # ── 标记身份状态，供 dispatcher 决策 ──
    final_card = updates.get("paper_id", state.get("paper_id", ""))
    final_machine = updates.get("machine_id", state.get("machine_id", ""))
    if final_card:
        updates["auth_level"] = "identified"      # 已识别：有 paper_id
    elif final_machine:
        updates["auth_level"] = "machine_only"     # 有机器号但未解析到用户（可能未上机）
    else:
        updates["auth_level"] = "anonymous"         # 匿名：客户端未传 machine_id

    return updates


def _facts_to_summary(facts: dict[str, list]) -> str:
    """从 facts 结构临时拼接画像摘要（画像生成前的兜底）"""
    parts = []
    for cat, items in facts.items():
        for item in items:
            key, val = item.get("key", ""), item.get("value", "")
            if not val:
                continue
            if isinstance(val, list):
                val = "、".join(str(v) for v in val)
            if key == "played_games":
                parts.append(f"常玩: {val}")
            elif key == "favorite_drinks":
                parts.append(f"爱喝: {val}")
            elif key == "favorite_snacks":
                parts.append(f"爱吃: {val}")
            elif key == "preferred_time":
                parts.append(f"偏好时段: {val}")
            elif key == "preferred_seat":
                parts.append(f"常坐: {val}")
            elif key == "last_order":
                parts.append(f"上次点单: {val}")
            elif key == "membership_tier":
                parts.append(f"会员: {val}")
    return "；".join(parts) if parts else ""
