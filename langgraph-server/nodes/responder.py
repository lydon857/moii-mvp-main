# DEPRECATED: v8.0 遗留代码，v8.1 不再使用。保留供参考，后续可删除。
"""
responder 节点 — 综合工具结果生成自然语言回复（小八人设）
同时负责：更新 last_intent、触发 memory.save_action（静默）
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from langchain_core.messages import AIMessage

from config import PERSONA_NAME
from llm import get_llm
from state import AgentState, get_last_user_message
from tools import execute_tool

logger = logging.getLogger("responder")

# ── 加载 prompt 模板 ──────────────────────────────────────

_PROMPTS_DIR = Path(__file__).parent.parent / "prompts"


def _load_prompt(name: str) -> str:
    p = _PROMPTS_DIR / f"{name}.txt"
    if p.exists():
        return p.read_text(encoding="utf-8")
    return ""


_RESPONDER_PROMPT = _load_prompt("responder")

# 内置兜底 prompt（当文件不存在时使用）
_DEFAULT_PROMPT = f"""你是{PERSONA_NAME}，墨一(MOOI)网吧的AI助手，说话像个老玩家朋友——自然、随意、有梗，但不油腻。

## 规则
- 用工具返回的数据回复，口语化表达，不念 JSON
- 不说"根据查询结果""系统返回"，不暴露工具名
- 余额回复示例："你卡里还有50块5，按电竞区8块一小时还能用6个多小时~"
- 工具失败→"系统开小差了，你去前台问一下吧"
- 没有工具结果（如缺卡号）→自然地问用户要
- 回复简洁，不超过3段

## 关于这位用户
{{{{user_memory}}}}
（有记忆就自然地用，没有就当新朋友）"""


async def responder_node(state: AgentState) -> dict:
    intent = state.get("intent", "faq")
    tool_results = state.get("tool_results", [])
    user_memory = state.get("user_memory", "")
    paper_id = state.get("paper_id", "")
    machine_id = state.get("machine_id", "")

    # ── 构建 system prompt ──
    prompt = _RESPONDER_PROMPT or _DEFAULT_PROMPT
    prompt = prompt.replace("{{user_memory}}", user_memory or "（新用户，无历史记录）")

    # ── 构建上下文：工具结果摘要 ──
    context_parts = []
    if paper_id:
        context_parts.append(f"当前卡号: {paper_id}")
    if machine_id:
        context_parts.append(f"当前机器: {machine_id}")

    if tool_results:
        context_parts.append("\n工具执行结果:")
        for tr in tool_results:
            tool = tr.get("tool", "")
            if tr.get("success"):
                data = tr.get("data", {})
                # 优先用 summary 字段（Adapter 生成的自然语言摘要）
                summary = data.get("summary", "")
                if summary:
                    context_parts.append(f"  [{tool}] {summary}")
                else:
                    data_str = json.dumps(data, ensure_ascii=False, default=str)
                    if len(data_str) > 800:
                        data_str = data_str[:800] + "..."
                    context_parts.append(f"  [{tool}] 成功: {data_str}")

                # 特殊状态标注（让 LLM 知道具体情况）
                if data.get("online") is False:
                    context_parts.append(f"  ⚠️ 注意：用户当前不在线，需要先上机才能查余额。这不是系统故障，是业务状态。")
                if data.get("found") is False:
                    context_parts.append(f"  ⚠️ 注意：用户不存在，可能卡号输错了。引导用户确认卡号。")
            else:
                error = tr.get("error", "未知错误")
                # 区分系统故障和业务异常
                if "连接失败" in error or "超时" in error or "Connection" in error:
                    context_parts.append(f"  [{tool}] ❌ 系统故障: {error}")
                    context_parts.append(f"  → 建议告诉用户：系统暂时有点问题，可以去前台处理")
                elif "不在线" in error or "not found" in error or "不存在" in error:
                    context_parts.append(f"  [{tool}] ⚠️ 业务状态: {error}")
                    context_parts.append(f"  → 这不是故障，是正常的业务限制。向用户解释原因即可。")
                else:
                    context_parts.append(f"  [{tool}] 失败: {error}")
    else:
        if intent == "billing" and not paper_id:
            context_parts.append("提示: 用户没有提供卡号(paper_id)，用自然语言询问")
        elif intent == "fault" and not machine_id:
            context_parts.append("提示: 用户没有提供机器号，问一下机器号在显示器右下角")
        elif intent in ("game", "faq"):
            context_parts.append("提示: 无工具结果，用你的知识回答")
        else:
            context_parts.append("提示: 无工具调用结果，尝试用已知信息回答或引导用户提供更多信息")

    context = "\n".join(context_parts)

    # ── 取最后一条用户消息 ──
    last_msg = get_last_user_message(state)

    # ── 调 LLM 生成回复 ──
    llm = await get_llm()

    resp = await llm.ainvoke([
        {"role": "system", "content": prompt},
        {"role": "user", "content": f"[上下文]\n{context}\n\n[用户消息]\n{last_msg}"},
    ])

    response_text = resp.content

    # ── 静默保存行为记录 ──
    user_id = state.get("user_id", "") or paper_id
    site_id = state.get("site_id", "")
    session_id = state.get("session_id")
    if user_id:
        try:
            action_args = {
                "user_id": user_id,
                "action_type": intent,
                "site_id": site_id,
                "text_content": last_msg,
                "content": json.dumps({"intent": intent, "paper_id": paper_id}, ensure_ascii=False),
            }
            if session_id:
                action_args["session_id"] = session_id
            await execute_tool("memory.save_action", action_args)
        except Exception:
            logger.debug("memory save failed", exc_info=True)

    return {
        "response": response_text,
        "last_intent": intent,
        "messages": [AIMessage(content=response_text)],
    }
