"""
蒸馏数据采集器 — 异步记录每次请求的完整链路数据
为后续 Router 蒸馏和回复蒸馏积累训练样本

表 distill_log 自动建表，字段覆盖：
  user_message / intent / confidence / path_type / tools_called / response
  latency_ms / llm_calls / llm_tokens / model / provider / cost_data(完整JSON)
"""

from __future__ import annotations

import json
import logging

from db_pool import get_pool

logger = logging.getLogger("distill")

_table_ensured = False


async def _ensure_table():
    global _table_ensured
    if _table_ensured:
        return
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS distill_log (
                id              BIGSERIAL PRIMARY KEY,
                conversation_id VARCHAR(64),
                user_id         VARCHAR(64),
                paper_id        VARCHAR(64),
                site_id         VARCHAR(64),
                user_message    TEXT NOT NULL,
                intent          VARCHAR(32),
                intent_confidence REAL,
                path_type       VARCHAR(32),
                tools_called    JSONB,
                response        TEXT,
                latency_ms      INT,
                llm_calls       INT DEFAULT 0,
                llm_tokens      INT DEFAULT 0,
                model           VARCHAR(64),
                provider        VARCHAR(16),
                used_deepseek   BOOLEAN DEFAULT FALSE,
                suggestions_gen INT DEFAULT 0,
                suggestions_ok  INT DEFAULT 0,
                guardrail_hits  JSONB,
                cost_data       JSONB,
                created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_distill_intent ON distill_log(intent, created_at DESC)"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_distill_path ON distill_log(path_type, created_at DESC)"
        )
    _table_ensured = True


async def log_request(
    conversation_id: str,
    user_message: str,
    intent: str,
    response: str,
    cost_data: dict | None = None,
    user_id: str = "",
    paper_id: str = "",
    site_id: str = "",
    intent_confidence: float | None = None,
    tools_called: list | None = None,
):
    """异步写入一条蒸馏日志，不阻塞主流程"""
    try:
        await _ensure_table()
        cd = cost_data or {}
        llm = cd.get("llm", {})
        sug = cd.get("suggestions", {})

        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.execute("""
                INSERT INTO distill_log
                    (conversation_id, user_id, paper_id, site_id,
                     user_message, intent, intent_confidence, path_type,
                     tools_called, response, latency_ms,
                     llm_calls, llm_tokens, model, provider, used_deepseek,
                     suggestions_gen, suggestions_ok, guardrail_hits, cost_data)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20)
            """,
                conversation_id, user_id, paper_id, site_id,
                user_message,
                intent,
                intent_confidence,
                cd.get("path_type", ""),
                json.dumps(tools_called or [], ensure_ascii=False),
                response[:2000] if response else "",
                cd.get("total_ms", 0),
                llm.get("calls", 0),
                llm.get("prompt_tokens", 0) + llm.get("completion_tokens", 0),
                "",  # model — 后续从 tracker 补充
                "deepseek" if llm.get("used_deepseek") else "ollama",
                llm.get("used_deepseek", False),
                sug.get("generated", 0),
                sug.get("approved", 0),
                json.dumps(sug.get("guardrail_violations", []), ensure_ascii=False),
                json.dumps(cd, ensure_ascii=False, default=str),
            )
    except Exception:
        logger.warning("distill log write failed", exc_info=True)
