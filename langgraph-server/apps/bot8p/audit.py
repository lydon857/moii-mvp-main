"""Phase 3.1 审计 — 把每次 /api/chat 的工具调用落到 bot8p_audit_log。

设计要点：
- 不在 tool handler 里落库（engine 层共享 moii，污染面太大），在入口层统一落
- 异步执行（asyncio.create_task），不阻塞对话主流程
- 异常静默吞（审计失败不影响对话）
- 敏感字段脱敏：手机号/身份证等不入库
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from typing import Any, Iterable

from core.db_pool import get_pool
from core.request_id import get_rid

logger = logging.getLogger(__name__)

# 不落审计的意图：纯对话，无工具调用
# 注意：不包含 "unknown" —— 一旦真出现 unknown intent 又带 tool_calls，
# 必须落审。空 tool_calls 短路在 log_tool_calls 里已经处理。
SKIP_INTENTS: frozenset[str] = frozenset(
    {"greeting", "chitchat", "clarify", "security_denial"}
)

# 敏感字段名（脱敏时匹配 key，不区分大小写）
_SENSITIVE_KEYS: frozenset[str] = frozenset(
    {"phone", "mobile", "id_card", "idcard", "identity", "password", "token"}
)

_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
_IDCARD_RE = re.compile(r"(?<!\d)(\d{17}[\dXx])(?!\d)")


def _mask_phone(s: str) -> str:
    return _PHONE_RE.sub(lambda m: m.group(1)[:3] + "****" + m.group(1)[-4:], s)


def _mask_idcard(s: str) -> str:
    return _IDCARD_RE.sub(lambda m: m.group(1)[:6] + "********" + m.group(1)[-4:], s)


def _scrub(value: Any) -> Any:
    """递归脱敏：匹配敏感键名整体掩码；字符串匹配手机号/身份证。"""
    if isinstance(value, dict):
        return {
            k: ("***" if k.lower() in _SENSITIVE_KEYS else _scrub(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_scrub(x) for x in value]
    if isinstance(value, str):
        return _mask_idcard(_mask_phone(value))
    return value


def _extract_tool_calls(final_state: dict) -> list[dict]:
    """从 graph final_state.agent_results 扁平化出所有 tool_calls。

    形如 {"tool": "manager.shift", "args": {...}, "result": {...}}。
    """
    calls: list[dict] = []
    for agent_result in final_state.get("agent_results") or []:
        result_obj = agent_result.get("result") if isinstance(agent_result, dict) else None
        tcs = (result_obj or {}).get("tool_calls") if isinstance(result_obj, dict) else None
        if isinstance(tcs, Iterable):
            for tc in tcs:
                if isinstance(tc, dict) and tc.get("tool"):
                    calls.append(tc)
    return calls


def _status_of(tc: dict) -> str:
    result = tc.get("result")
    if isinstance(result, dict) and result.get("success") is False:
        return "failed"
    return "executed"


async def _write_rows(rows: list[tuple]) -> None:
    if not rows:
        return
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.executemany(
            """
            INSERT INTO bot8p_audit_log
              (operator_id, store_id, request_id, intent, tool_name,
               params, result, status, executed_at)
            VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7::jsonb, $8, NOW())
            """,
            rows,
        )


async def log_tool_calls(operator_id: str, intent: str, final_state: dict) -> None:
    """将本次 /api/chat 里所有工具调用写入审计表。

    永远不抛异常 — 审计失败不能影响对话回复。
    """
    try:
        if intent in SKIP_INTENTS:
            return
        calls = _extract_tool_calls(final_state)
        if not calls:
            return

        # 服务端注入的 site_id 不在 LLM args 里，这里从 graph state 补进来，
        # 方便未来多店回溯（非 PII，不过脱敏白名单）。
        site_id = (final_state.get("site_id") or "").strip()
        # store_id 列在 bot8p 库（01-create-bot8p-tables.sql）是 NOT NULL；
        # moii 库 ALTER 后是 nullable，但写入侧统一兜底，保证 F7 切库不爆。
        store_id = site_id or "unknown"

        # request_id：从 FastAPI middleware 的 ContextVar 拿；fire-and-forget
        # 走 asyncio.create_task 会保留 contextvar（Py3.7+）。reviewer 强调若
        # 这里写 NULL，reconcile 按 request_id 分组会全部塌成一桶 —— 兜底生成
        # uuid 而不是落空串。
        rid = get_rid()
        if not rid or rid == "-":
            rid = uuid.uuid4().hex[:16]

        rows: list[tuple] = []
        for tc in calls:
            tool_name = tc.get("tool", "")
            args = dict(tc.get("args") or {})
            if site_id and "site_id" not in args:
                args["site_id"] = site_id
            args_scrubbed = _scrub(args)
            result_scrubbed = _scrub(tc.get("result") or {})
            rows.append(
                (
                    operator_id or "",
                    store_id,
                    rid,
                    intent or "",
                    tool_name,
                    json.dumps(args_scrubbed, ensure_ascii=False, default=str),
                    json.dumps(result_scrubbed, ensure_ascii=False, default=str),
                    _status_of(tc),
                )
            )
        await _write_rows(rows)
    except Exception:
        logger.exception("bot8p 审计落库失败 operator=%s intent=%s", operator_id, intent)


def schedule_audit(operator_id: str, intent: str, final_state: dict) -> None:
    """主流程里 fire-and-forget 入口；挂到当前 loop。"""
    try:
        task = asyncio.create_task(
            log_tool_calls(operator_id, intent, final_state)
        )
        # 避免 "Task was destroyed but it is pending" 警告
        def _on_audit_done(t: asyncio.Task) -> None:
            if t.exception():
                logger.error("bot8p 审计任务异常: %s", t.exception())

        task.add_done_callback(_on_audit_done)
    except RuntimeError:
        logger.debug("schedule_audit: 当前不在 event loop，跳过")
