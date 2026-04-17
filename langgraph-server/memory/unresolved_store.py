"""Issue #50 — 未解决问题采集（场所侧落库 + 平台同步预留）

不注册到 tool registry：仅由 dispatcher 后置钩子内部调用，
避免被 LLM 误触发（"帮我把问题记下来"这类无意义调用）。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from core.db_pool import get_pool

logger = logging.getLogger(__name__)


# Dispatcher 后置钩子关键词（放这里而非 dispatcher.py，
# 方便无 langgraph/langchain 环境下做纯函数单测）
_DONT_KNOW_KW = (
    "不知道", "不太清楚", "查不到", "无法回答",
    "帮不上忙", "没找到", "抱歉", "超出",
)


def should_capture(intent: str, result: dict | None) -> str | None:
    """判断一个 agent 子结果是否需要落 unresolved_questions。

    返回 trigger_reason 或 None。纯函数、不访问 DB、不抛异常。

    触发点：
    - out_of_scope     — router 已判出超范围
    - empty_answer     — agent 返回空回复
    - tools_all_failed — 非空 tool_calls 且全部 success=false
    - dont_know_phrase — answer 命中关键词
    """
    if intent == "out_of_scope":
        return "out_of_scope"
    if not result:
        return "empty_answer"
    answer = (result.get("answer") or "").strip()
    if not answer:
        return "empty_answer"
    tool_calls = result.get("tool_calls") or []
    if tool_calls and all(
        not (tc.get("result") or {}).get("success", True) for tc in tool_calls
    ):
        return "tools_all_failed"
    if any(kw in answer for kw in _DONT_KNOW_KW):
        return "dont_know_phrase"
    return None


async def save_unresolved_question(
    *,
    site_id: str,
    question: str,
    trigger_reason: str,
    paper_id: str | None = None,
    conversation_id: str | None = None,
    intent: str | None = None,
    agent_name: str | None = None,
    agent_response: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
) -> int:
    """写入一条未解决问题，返回新记录的 id。

    - site_id 为空直接抛 ValueError，防止写入失去多店隔离能力的脏数据。
    - tool_calls 以 JSONB 存；list[dict] 保留原结构供后续诊断。
    - 调用方应 try/except 包住，DB 故障不应传导到用户对话。
    """
    if not site_id:
        raise ValueError("site_id 不能为空（多店隔离硬约束）")
    if not question or not question.strip():
        raise ValueError("question 不能为空")
    if not trigger_reason:
        raise ValueError("trigger_reason 不能为空")

    tool_calls_json = json.dumps(tool_calls) if tool_calls else None

    pool = await get_pool()
    async with pool.acquire() as conn:
        new_id: int = await conn.fetchval(
            """
            INSERT INTO unresolved_questions (
                paper_id, site_id, conversation_id, question,
                intent, agent_name, trigger_reason,
                agent_response, tool_calls
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb)
            RETURNING id
            """,
            paper_id or None,
            site_id,
            conversation_id or None,
            question.strip(),
            intent or None,
            agent_name or None,
            trigger_reason,
            agent_response or None,
            tool_calls_json,
        )
    logger.info(
        "unresolved saved id=%s site=%s reason=%s intent=%s",
        new_id, site_id, trigger_reason, intent,
    )
    return new_id
