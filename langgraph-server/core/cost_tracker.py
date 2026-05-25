"""
成本追踪器 — 借鉴 Claude Code cost-tracker.ts
追踪每次对话的 LLM 调用次数、token 消耗、推理时间、工具调用、路径类型
为"门店用 7b 还是 14b"和"云端费用控制"提供数据支撑
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from contextvars import ContextVar

logger = logging.getLogger("cost-tracker")

# 当前请求的追踪器（用 contextvars 跨异步传递）
_current_tracker: ContextVar["RequestTracker | None"] = ContextVar("current_tracker", default=None)


@dataclass
class LLMCall:
    """单次 LLM 调用记录"""
    model: str = ""
    provider: str = ""           # ollama / deepseek
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_ms: int = 0
    purpose: str = ""            # router / agent_react / aggregator_merge / single_shot


@dataclass
class ToolCall:
    """单次工具调用记录"""
    tool_name: str = ""
    duration_ms: int = 0
    success: bool = True
    cached: bool = False


@dataclass
class RequestTracker:
    """单次请求的完整追踪"""
    start_time: float = 0
    end_time: float = 0

    # 路径
    path_type: str = ""          # fast_path / faq_instant / game_instant / single_shot / react / react_prefetch
    intent: str = ""
    conversation_id: str = ""
    app: str = ""                # 按 app 切成本（F8）

    # LLM
    llm_calls: list[LLMCall] = field(default_factory=list)
    total_llm_calls: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_llm_duration_ms: int = 0
    # 本地/云端细分
    local_calls: int = 0
    cloud_calls: int = 0
    local_tokens: int = 0  # prompt+completion
    cloud_tokens: int = 0

    # 工具
    tool_calls: list[ToolCall] = field(default_factory=list)
    total_tool_calls: int = 0
    total_tool_cached: int = 0

    # 是否 fallback 到云端
    used_deepseek: bool = False

    # 产品 AI 建议追踪
    suggestions_generated: int = 0      # 增强器产生的候选数
    suggestions_approved: int = 0       # 决策引擎通过的数
    suggestions_rendered: list = field(default_factory=list)  # 实际展示的
    guardrail_violations: list = field(default_factory=list)  # 护栏违规

    def to_dict(self) -> dict:
        total_ms = int((self.end_time - self.start_time) * 1000) if self.end_time else 0
        return {
            "app": self.app,
            "path_type": self.path_type,
            "intent": self.intent,
            "total_ms": total_ms,
            "llm": {
                "calls": self.total_llm_calls,
                "prompt_tokens": self.total_prompt_tokens,
                "completion_tokens": self.total_completion_tokens,
                "duration_ms": self.total_llm_duration_ms,
                "used_deepseek": self.used_deepseek,
                "local_calls": self.local_calls,
                "cloud_calls": self.cloud_calls,
                "local_tokens": self.local_tokens,
                "cloud_tokens": self.cloud_tokens,
            },
            "tools": {
                "calls": self.total_tool_calls,
                "cached": self.total_tool_cached,
            },
            "suggestions": {
                "generated": self.suggestions_generated,
                "approved": self.suggestions_approved,
                "rendered": self.suggestions_rendered,
                "guardrail_violations": self.guardrail_violations,
            },
        }


def start_tracking(conversation_id: str = "") -> RequestTracker:
    """开始追踪一次请求"""
    app = os.getenv("APP", "moii") or "moii"
    tracker = RequestTracker(start_time=time.time(), conversation_id=conversation_id, app=app)
    _current_tracker.set(tracker)
    return tracker


def get_tracker() -> RequestTracker | None:
    """获取当前请求的追踪器"""
    return _current_tracker.get()


def finish_tracking() -> dict | None:
    """结束追踪，输出汇总日志，返回追踪数据"""
    tracker = _current_tracker.get()
    if not tracker:
        return None

    tracker.end_time = time.time()
    data = tracker.to_dict()

    total_s = data["total_ms"] / 1000
    llm_s = data["llm"]["duration_ms"] / 1000
    path = data["path_type"] or data["intent"] or "unknown"

    sug = data["suggestions"]
    sug_info = f"Sug: {sug['generated']}→{sug['approved']}" if sug["generated"] else "Sug: 0"
    if sug["guardrail_violations"]:
        sug_info += f" ⚠{len(sug['guardrail_violations'])}违规"

    llm_data = data["llm"]
    logger.info(
        f"[cost][{data['app']}] {path} | {total_s:.1f}s | "
        f"LLM: {llm_data['calls']}次 {llm_s:.1f}s "
        f"(local={llm_data['local_calls']}/{llm_data['local_tokens']}tk "
        f"cloud={llm_data['cloud_calls']}/{llm_data['cloud_tokens']}tk) | "
        f"Tools: {data['tools']['calls']}次 (cached={data['tools']['cached']}) | "
        f"{sug_info} | "
        f"deepseek={'Y' if llm_data['used_deepseek'] else 'N'}"
    )

    _current_tracker.set(None)
    return data


def track_llm_call(
    model: str = "",
    provider: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    duration_ms: int = 0,
    purpose: str = "",
):
    """记录一次 LLM 调用。provider 为空时从 llm 模块的 ContextVar 读取实际服务者"""
    tracker = _current_tracker.get()
    if not tracker:
        return
    if not provider:
        try:
            from core.llm import get_last_provider
            provider = get_last_provider()
        except Exception:
            pass
    call = LLMCall(
        model=model, provider=provider,
        prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
        duration_ms=duration_ms, purpose=purpose,
    )
    tracker.llm_calls.append(call)
    tracker.total_llm_calls += 1
    tracker.total_prompt_tokens += prompt_tokens
    tracker.total_completion_tokens += completion_tokens
    tracker.total_llm_duration_ms += duration_ms
    tokens = prompt_tokens + completion_tokens
    if provider == "ollama":
        tracker.local_calls += 1
        tracker.local_tokens += tokens
    elif provider:
        tracker.cloud_calls += 1
        tracker.cloud_tokens += tokens
        if provider == "deepseek":
            tracker.used_deepseek = True


def track_tool_call(tool_name: str = "", duration_ms: int = 0, success: bool = True, cached: bool = False):
    """记录一次工具调用"""
    tracker = _current_tracker.get()
    if not tracker:
        return
    call = ToolCall(tool_name=tool_name, duration_ms=duration_ms, success=success, cached=cached)
    tracker.tool_calls.append(call)
    tracker.total_tool_calls += 1
    if cached:
        tracker.total_tool_cached += 1


def set_path_type(path_type: str):
    """设置请求路径类型"""
    tracker = _current_tracker.get()
    if tracker:
        tracker.path_type = path_type


def set_intent(intent: str):
    """设置意图"""
    tracker = _current_tracker.get()
    if tracker:
        tracker.intent = intent


def track_suggestions(generated: int, approved: int, rendered: list[str]):
    """记录建议追踪数据"""
    tracker = _current_tracker.get()
    if tracker:
        tracker.suggestions_generated = generated
        tracker.suggestions_approved = approved
        tracker.suggestions_rendered = rendered
