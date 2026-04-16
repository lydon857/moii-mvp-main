"""
MOOI v8 — LangGraph AgentState 定义
替代 Dify 的 conversation_variables，提供完整的跨轮次状态管理
"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.graph.message import add_messages


def get_last_user_message(state: dict) -> str:
    """从 state.messages 中提取最后一条用户消息的文本内容。"""
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            return msg.content
    return ""


class PlanStep(TypedDict, total=False):
    """单步计划"""
    step: int
    action: str          # 动作描述
    tool: str            # 工具名 e.g. "billing.balance"
    args: dict           # 工具参数
    depends_on: list[int]  # 依赖的步骤序号（用于条件执行）


class ToolResult(TypedDict, total=False):
    """单个工具执行结果"""
    step: int
    tool: str
    success: bool
    data: dict
    error: str


class AgentState(TypedDict, total=False):
    """
    LangGraph 全局状态，所有节点共享读写。

    对比 v7 Dify conversation_variables:
    - paper_id / machine_id / site_id → 直接对应
    - last_intent → 直接对应
    - user_memory → 直接对应
    - 新增: intent, confidence, plan, tool_results（v7 无法做到）
    """

    # ── 消息历史（LangGraph 自动管理追加） ──
    messages: Annotated[list[BaseMessage], add_messages]

    # ── 会话标识（落 unresolved_questions 等后置钩子读） ──
    conversation_id: str

    # ── 用户上下文（跨轮次保持） ──
    paper_id: str             # 8圈会员ID
    machine_id: str           # 客户机ID（如 PC017）
    user_name: str            # 用户姓名（来自 queryClientUser）
    site_id: str              # 门店/场所ID
    session_id: int           # 画像服务的会话ID（用于行为记录+会话结束学习）
    user_memory: str          # 自然语言画像摘要，从 user.init 加载
    auth_level: str           # identified / machine_only / anonymous
    input_modality: str       # text | voice — 语音时 aggregator 压缩回复 ≤ VOICE_REPLY_MAX_CHARS

    # ── 路由结果（每轮更新） ──
    intent: str               # billing / fault / food / game / faq / multi / unknown
    confidence: float         # 路由置信度 0~1
    last_intent: str          # 上一轮意图，用于追问检测

    # ── 规划与执行（每轮更新，兼容旧 planner+executor 模式） ──
    plan: list[PlanStep]
    tool_results: Annotated[list[ToolResult], operator.add]  # 追加模式

    # ── 多 Agent 协同（v8.1 新增） ──
    agent_results: list[dict]  # dispatcher 分派各 Agent 后的结果列表
    # 每个元素: {"intent": str, "sub_query": str, "result": {"answer": str, "tool_calls": list, "success": bool}}

    # ── 最终输出 ──
    response: str             # aggregator/responder 生成的最终回复
