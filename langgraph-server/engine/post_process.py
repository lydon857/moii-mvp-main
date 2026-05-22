"""
统一后处理 Pipeline — aggregator 的唯一注入点
增强器 → 决策引擎 → 模板渲染 → LLM 润色(可选) → 护栏

所有路径（fast_path / single_shot / react / multi）的最终回复都经过这里。
"""

from __future__ import annotations

import asyncio
import json
import logging

from typing import Callable

from engine.reply_enhancer import enhance
from engine.decision_engine import decide, DecisionContext, Suggestion
from engine.guardrail import guardrail_check, sanitize_core_answer
from core.llm import get_llm
from core.cost_tracker import track_suggestions

logger = logging.getLogger("post_process")

# app 注入的 suggestion 渲染器。engine 是 app-agnostic，不能静态 import 某个 app 的实现
# （旧代码 `from apps.moii.suggestion_templates import render_suggestions` 违反
# bot8p ↛ moii 边界契约）。moii 在 apps/moii/main.py 导入期注册自己的 render_suggestions；
# 无 suggestion 的 app（如 bot8p 查询机器人）不注册 = 默认 no-op。
_suggestion_renderer: Callable[[list], list[dict]] = lambda approved: []


def register_suggestion_renderer(fn: Callable[[list], list[dict]]) -> None:
    """app 注册自己的 suggestion 渲染器（list[Suggestion] -> list[dict]）。"""
    global _suggestion_renderer
    _suggestion_renderer = fn

# ── LLM 润色 Prompt ──
_RENDER_PROMPT = """你是小墨，网吧的搭子。用下面的信息回复用户。

1. 先回答 core_answer（这是用户问的）
2. facts 自然融入（比如"还能玩到明早6点"）
3. suggestion_texts 里的文案照用，不要改变数字和金额
4. 重点推荐的文案说得明确一些，普通建议轻轻带过
5. 用"你"不用"您"，像朋友聊天
6. 不超过3句话
7. 不要说"根据系统""根据画像"这种话
8. 纯文本回复，不要用任何HTML标签"""


async def post_process_pipeline(
    core_answer: str,
    intent: str,
    tool_calls: list[dict],
    user_memory: str,
    session_id: str = "",
    paper_id: str = "",
    user_message: str = "",
) -> str:
    """
    统一后处理入口。
    输入: agent 的 core_answer + tool_calls + state 信息
    输出: 增强后的最终回复
    """
    try:
        # ── 1. 增强 ──
        enhanced = enhance(
            intent=intent,
            tool_results=tool_calls,
            user_memory=user_memory,
            user_message=user_message,
        )

        # ── 2. 决策 ──
        ctx = DecisionContext(
            intent=intent,
            session_id=session_id,
            paper_id=paper_id,
            user_message=user_message,
            balance=enhanced.facts.get("balance"),
            hour=enhanced.facts.get("hour", __import__("datetime").datetime.now().hour),
            features=enhanced.features,
            profile=enhanced.profile,
        )
        approved = decide(enhanced.suggestions, ctx)

        # ── 3. 模板渲染 ──（app 注入；未注册的 app = no-op）
        rendered = _suggestion_renderer(approved)

        # 埋点
        track_suggestions(
            generated=len(enhanced.suggestions),
            approved=len(approved),
            rendered=[r["text"] for r in rendered],
        )

        # 没有建议也没有 facts → 直接返回 core_answer
        if not rendered and not enhanced.facts:
            return sanitize_core_answer(core_answer)

        # ── 4. 分离 money 和 non-money ──
        money_texts = [r for r in rendered if r.get("is_money")]
        non_money_texts = [r for r in rendered if not r.get("is_money")]

        # ── 5. 如果只有 money 建议（不需要 LLM）──
        if not non_money_texts and not enhanced.facts:
            parts = [sanitize_core_answer(core_answer)]
            for mt in money_texts:
                parts.append(mt["text"])
            return "\n".join(parts)

        # ── 6. 有 facts 或 non-money 建议 → LLM 润色 ──
        # 只传与已审批建议相关的 profile 字段，避免 LLM 凭空推荐
        approved_types = {s.type for s in approved}
        safe_profile = {k: v for k, v in enhanced.profile.items() if v}
        if "continue_game" not in approved_types and "overnight_game" not in approved_types:
            safe_profile.pop("games", None)
        if "pair_drink" not in approved_types and "suggest_favorite" not in approved_types:
            safe_profile.pop("drinks", None)
            safe_profile.pop("foods", None)

        llm_input = {
            "core_answer": core_answer,
            "facts": enhanced.facts,
            "suggestion_texts": non_money_texts,
            "profile": safe_profile,
        }

        try:
            llm = await get_llm(temperature=0.4, json_mode=False)
            prompt_content = f"{_RENDER_PROMPT}\n\n输入:\n{json.dumps(llm_input, ensure_ascii=False, default=str)}"
            resp = await asyncio.wait_for(
                llm.ainvoke([
                    {"role": "system", "content": prompt_content},
                    {"role": "user", "content": user_message or "回复用户"},
                ]),
                timeout=10,
            )
            answer = resp.content.strip()
        except asyncio.TimeoutError:
            logger.warning("LLM 润色超时 (>10s)，降级拼接")
            parts = [sanitize_core_answer(core_answer)]
            if enhanced.facts.get("time_desc"):
                parts.append(enhanced.facts["time_desc"])
            answer = "，".join(parts)
        except Exception as e:
            logger.warning(f"LLM 润色失败: {e}")
            # 降级：core_answer + facts 手动拼接
            parts = [sanitize_core_answer(core_answer)]
            if enhanced.facts.get("time_desc"):
                parts.append(enhanced.facts["time_desc"])
            answer = "，".join(parts)

        # ── 7. 护栏 ──
        checked = guardrail_check(answer, approved, rendered)
        if checked is None:
            # 硬拦截 → 降级到 core_answer（不含建议）
            return sanitize_core_answer(core_answer)

        # ── 8. money 文案拼接（不经 LLM，去重后追加）──
        import re as _re
        if money_texts:
            for mt in money_texts:
                key_nums = set(_re.findall(r'\d+', mt["text"]))
                already_in = key_nums and all(n in checked for n in key_nums if len(n) >= 2)
                if not already_in:
                    checked += "\n" + mt["text"]

        return checked

    except Exception as e:
        logger.error(f"post_process_pipeline 异常: intent={intent} error={type(e).__name__}: {e}")
        return sanitize_core_answer(core_answer)
