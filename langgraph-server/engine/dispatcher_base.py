"""[F4 / #149] dispatcher 节点抽象基类 — 跨 app 共享层。

沿用 F3 的 L1 base + L3 注入约定（同 engine/router_base.py、engine/intake_base.py）：
- L1 base（本文件）：纯 Strategy，零业务词表 / 零 app-specific intent 名
- L3 注入（apps/bot8p/nodes/dispatcher.py）：实例化 DispatcherBase + 传 DispatcherConfig

修复 review #149 P1.2：MOII dispatcher（engine/nodes/dispatcher.py）的 context builder
只构造 paper_id/machine_id/site_id/user_memory（C 端字段），bot8p 复用它会丢店长侧
shop_id/store_id/shop_facts。base 把"构造 agent 上下文"收成 `context_builder` hook，
由 L3 决定塞哪些字段。

Phase 1 边界（同 router/intake）：MOII 不迁移，engine/nodes/dispatcher.py 原样保留，
build_graph 默认 dispatcher_fn=None 仍走它（保 MOII 行为零破坏）。base 自带通用 helper
（_extract_history / _decompose_intents / _run_agents_parallel），Phase 2 可让 MOII 收敛。

返回契约：dispatch() 只返 **partial updates** dict（`{"agent_results": [...]}`），
不返 last_intent —— 后者由 aggregator 计算（含 transient-intent 抑制，见
engine/nodes/aggregator.py），dispatcher 抢写会破坏追问链（架构 review 2026-05-21 P1）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from langchain_core.messages import AIMessage, HumanMessage

from core.state import get_last_user_message
from engine.skill_loader import (
    list_skills,
    load_system_responses,
    run_skill_agent,
)

logger = logging.getLogger(__name__)

BaseState = dict[str, Any]
# (intent, auth_level, last_msg) -> 模板答案（命中即降级、不调 agent）| None（放行）
AuthGate = Callable[[str, str, str], str | None]


@dataclass
class DispatcherConfig:
    """L3 应用通过 `DispatcherBase(config)` 注入的配置（纯 Strategy）。

    必填：
    - app: "moii" | "bot8p" — 归因 + namespace
    - context_builder: (state) -> dict — 拼 skill agent 上下文。**P1.2 修复点**：
      L3 自己决定塞哪些 state 字段（bot8p 塞 shop_id/store_id/...，不塞 C 端字段）。

    可选：
    - template_intents: 直接取 responses.json 模板、不调 skill 的 intent 集合。
      clarify 特殊：按 last_intent 取 clarify_by_intent[last_intent]，兜底 clarify_default。
    - blocked_intents: {intent: responses.json key} — 功能未接通的 intent 走固定模板
      （如 bot8p config_modify 写接口未接 → config_modify_blocked）。
    - auth_gate: 命中需鉴权 intent 且未鉴权时返模板降级。multi 分解后对每个子意图重跑
      （防 multi 绕过鉴权，安全 review 2026-05-21 P1）。bot8p M1 传 None（操作员鉴权 M1-T1 才接）。
    """

    app: str
    context_builder: Callable[[BaseState], dict]
    template_intents: frozenset[str] = frozenset()
    blocked_intents: dict[str, str] = field(default_factory=dict)
    auth_gate: AuthGate | None = None


def _agent_result(intent: str, answer: str) -> dict:
    """把模板字符串包成 aggregator 期望的 agent_result 信封。

    aggregator 读 r["result"]["answer"] / ["tool_calls"] / ["success"]
    （engine/nodes/aggregator.py），缺字段会 KeyError。
    """
    return {
        "intent": intent,
        "result": {"answer": answer, "tool_calls": [], "success": True},
    }


def _extract_history(messages: list, n: int = 6) -> list[tuple[str, str]]:
    """提取最近 N 轮对话（不含当前轮），供 run_skill_agent 注入。"""
    history: list[tuple[str, str]] = []
    for msg in messages:
        if isinstance(msg, HumanMessage):
            history.append(("user", msg.content))
        elif isinstance(msg, AIMessage):
            history.append(("assistant", msg.content))
    if history and history[-1][0] == "user":
        history = history[:-1]
    return history[-n:]


def _build_decompose_system() -> str:
    """多意图分解 prompt，可用意图列表从 list_skills()（按当前 app）动态生成。"""
    available = ", ".join(list_skills())
    return (
        "你是意图分解器。把用户的多意图消息拆分成独立的子任务。\n\n"
        "输出严格 JSON 数组，每个元素是一个子任务：\n"
        '[{"intent": "意图类别", "sub_query": "这部分要做什么"}]\n\n'
        f"可用意图: {available}"
    )


async def _decompose_intents(message: str) -> list[dict]:
    """用 LLM 把多意图消息拆成子任务（分类场景，强制本地模型）。"""
    from core.config import ROUTER_USE_LOCAL
    from core.llm import get_llm

    llm = await get_llm(
        temperature=0.1,
        json_mode=True,
        prefer="ollama" if ROUTER_USE_LOCAL else None,
    )
    resp = await llm.ainvoke([
        {"role": "system", "content": _build_decompose_system()},
        {"role": "user", "content": message},
    ])
    try:
        tasks = json.loads(resp.content)
        if not isinstance(tasks, list):
            tasks = [tasks]
        valid = [
            t for t in tasks
            if isinstance(t, dict) and t.get("intent") in list_skills() and "sub_query" in t
        ]
        return valid if valid else [{"intent": "clarify", "sub_query": message}]
    except (json.JSONDecodeError, ValueError):
        return [{"intent": "clarify", "sub_query": message}]


async def _run_agents_parallel(
    sub_tasks: list[dict], context: dict, history=None
) -> list[dict]:
    """并行跑多个 skill agent；单个失败不拖垮其余（return_exceptions）。"""

    async def _run_one(task: dict) -> dict:
        intent = task["intent"]
        sub_query = task["sub_query"]
        result = await run_skill_agent(intent, sub_query, context, history=history)
        return {"intent": intent, "sub_query": sub_query, "result": result}

    results = await asyncio.gather(
        *[_run_one(t) for t in sub_tasks], return_exceptions=True
    )
    agent_results: list[dict] = []
    for r in results:
        if isinstance(r, Exception):
            logger.warning("sub-agent failed: %s", r)
            agent_results.append(
                {"intent": "error", "result": {"answer": f"子任务执行出错: {r}", "success": False}}
            )
        else:
            agent_results.append(r)
    return agent_results


class DispatcherBase:
    """跨 app 共享的 dispatcher 骨架。dispatch() 是 (state)->partial-dict 的 LangGraph 节点。"""

    def __init__(self, config: DispatcherConfig) -> None:
        if config.app not in ("moii", "bot8p"):
            raise ValueError(
                f"DispatcherConfig.app 必须是 'moii' 或 'bot8p'，得到 {config.app!r}"
            )
        self.config = config

    def _resolve_template(self, intent: str, state: BaseState) -> str:
        r = load_system_responses()
        if intent == "clarify":
            last_intent = state.get("last_intent", "")
            by_intent = r.get("clarify_by_intent", {}) or {}
            return by_intent.get(last_intent) or r.get("clarify_default", "说具体点我好帮你~")
        val = r.get(intent)
        if isinstance(val, list):
            return random.choice(val) if val else ""
        return val or ""

    async def dispatch(self, state: BaseState) -> dict:
        cfg = self.config
        intent = state.get("intent", "") or ""
        last_msg = get_last_user_message(state)

        try:
            context = cfg.context_builder(state)
        except Exception as e:
            logger.warning("context_builder failed: %s", e, exc_info=True)
            context = {}

        history = _extract_history(state.get("messages", []))
        auth_level = state.get("auth_level", "")

        # 1. 鉴权降级（早返）
        if cfg.auth_gate is not None:
            gated = cfg.auth_gate(intent, auth_level, last_msg)
            if gated is not None:
                return {"agent_results": [_agent_result(intent, gated)]}

        # 2. 功能未接通的 intent → 固定模板（早返）
        if intent in cfg.blocked_intents:
            answer = load_system_responses().get(cfg.blocked_intents[intent], "这个暂时还不支持~")
            return {"agent_results": [_agent_result(intent, answer)]}

        # 3. 系统模板 intent（早返）
        if intent in cfg.template_intents:
            return {"agent_results": [_agent_result(intent, self._resolve_template(intent, state))]}

        # 4. 多意图：分解 → 子意图重跑 auth_gate（防绕过）→ 并行分派
        if intent == "multi":
            sub_tasks = await _decompose_intents(last_msg)
            results: list[dict] = []
            runnable: list[dict] = []
            for t in sub_tasks:
                gated = cfg.auth_gate(t["intent"], auth_level, last_msg) if cfg.auth_gate else None
                if gated is not None:
                    results.append(_agent_result(t["intent"], gated))
                else:
                    runnable.append(t)
            if runnable:
                results.extend(await _run_agents_parallel(runnable, context, history=history))
            return {"agent_results": results}

        # 5. 单意图：直接分派 skill agent
        result = await run_skill_agent(intent, last_msg, context, history=history)
        return {"agent_results": [{"intent": intent, "result": result}]}
