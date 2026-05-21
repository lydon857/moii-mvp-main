"""[Q1 / L4-Agent 动作流] action_flow 节点 + ActionDef 抽象。

L4 动作流核心节点：在 dispatcher → planner/executor → responder 链路前
增加 action_flow 节点，负责"嗅探上下文 + 决定是否插入主动动作"。

链路位置（架构 v1.1 §1 + Q1 描述）：

    intake → router → action_flow → dispatcher → aggregator → END
                          ↑
                  本节点：遍历注册的 ActionDef，第一个 trigger 命中的 execute

Phase 1（本 PR）：仅落地 ActionDef 抽象 + register API + action_flow_node
**noop default**（无 action 注册时返 {}，moii 现链路完全不破）。

Phase 2（Q2 CareRulesEngine / Q3 饮食主动推送 / Q4 游戏主动推荐 / Q5 设备调整）：
逐个填具体 ActionDef，注册到 lifespan 启动期。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

# 类型别名
BaseState = dict[str, Any]
StateUpdate = dict[str, Any]

# 触发条件：检查 state 是否符合该 action 的触发条件
TriggerFn = Callable[[BaseState], Awaitable[bool]]

# 执行体：触发后跑的动作，返 partial state update（被 LangGraph merge 进 state）
ExecuteFn = Callable[[BaseState], Awaitable[StateUpdate]]


@dataclass(frozen=True)
class ActionDef:
    """L4 动作流定义。一个 ActionDef 含 3 个字段：

    - name: 动作名（如 "balance_low_push" / "food_push_18_30" / "game_push_returning_player"）
    - trigger: 嗅探函数（async）— 输入 state 输出 bool（True=该跑这个 action）
    - execute: 执行体（async）— 输入 state 输出 **partial state update dict**

    设计原则（Karpathy 4 原则）：
    - 触发条件和执行体显式拆分（不要在 execute 内再做判断）
    - 执行体返回 partial update（不返完整 state，避免 LangGraph reducer 重复 merge —
      参考 PR2c (#143) IntakeBase 的同样教训）
    - trigger 应该快（不调 LLM），execute 可以慢（调 skill / 调上游 API）

    **execute 返回值契约**（陈洪印 review #146 P2 #1 / #2 + v2 P1）：
    - 必须返 dict 或 None；非 dict 类型由 action_flow_node 静默 drop（保险，不阻塞主流程）
    - **Phase 1 允许**返的 key（与下游 dispatcher/aggregator 契约对齐）：
        * `intent` / `confidence`: 改写 router 决策（动作流可重定向意图，如把空闲嗅探
          导向 game 推送 → 让 dispatcher 走 game agent）
        * `last_intent` / `last_clarify_query`: 补会话上下文
        * 自定义 state hint / context 字段（如 app 专属 facts / 临时标记）
    - **不要返的 key**：
        * `messages`（HumanMessage 链路只在 intake/aggregator 改）
        * `response`（最终回复由 aggregator 生成）
        * `agent_results`（Phase 1 graph 仍线性 router → action_flow → dispatcher → aggregator，
          没有条件边跳过 dispatcher。action_flow 写 `agent_results` 会被 dispatcher 覆盖。
          Phase 2 真需要"主动推送直接拼回复"时，先加条件路由 + 测试 + 文档同步再启用）
    - 即只能改 router 决策 / 补上下文，不能直接产生 agent 输出
    """
    name: str
    trigger: TriggerFn
    execute: ExecuteFn


# ── 动作注册 ─────────────────────────────────────────────
# 用 list 而不是 dict — 注册顺序即触发优先级（第一个 trigger 命中的胜出）。
# 全局 list 是 module-level — lifespan 启动期一次性注册，运行时只读。
#
# **跨 app 隔离约定**（陈洪印 review #146 P2 #3）：
# Phase 1 单 app 单进程，registry 默认空。Phase 2 注册具体 action 时，trigger 函数
# 必须先检查 state 里的 app 标识（如 state.get("app") 或 schema 类型）做隔离，否则
# moii/bot8p 共进程时一个 app 的 action 可能在另一个 app 的 state 上触发。
# Phase 2 实施 (Q2-Q5) 时若需更强保证（per-app registry / namespaced register），
# 升级为 dict[str, list[ActionDef]] 按 app 拆分。
_ACTION_REGISTRY: list[ActionDef] = []


def register_action(action: ActionDef) -> None:
    """[Q1] 注册一个 ActionDef 到全局 registry。

    应在 lifespan 启动期调用，运行时不再变动。

    raise: ValueError 如果同名 action 已注册（防 typo 重复注册）。
    """
    if not isinstance(action, ActionDef):
        raise TypeError(f"register_action 接受 ActionDef 实例，得到 {type(action).__name__}")
    if any(a.name == action.name for a in _ACTION_REGISTRY):
        raise ValueError(f"action name 已注册: {action.name!r}")
    _ACTION_REGISTRY.append(action)
    logger.info("action 注册: %s（当前共 %d 个）", action.name, len(_ACTION_REGISTRY))


def clear_registry() -> None:
    """[测试用] 清空注册表 — 仅 pytest fixture 应该调用。"""
    _ACTION_REGISTRY.clear()


def list_actions() -> list[str]:
    """看当前注册的所有 action name（log / debug 用）"""
    return [a.name for a in _ACTION_REGISTRY]


# ── 节点函数 ────────────────────────────────────────────


async def action_flow_node(state: BaseState) -> StateUpdate:
    """[Q1] L4 动作流嗅探节点 — graph 路径 router → 本节点 → dispatcher。

    工作流：
    1. 遍历 _ACTION_REGISTRY（按注册顺序）
    2. 第一个 trigger 命中的 action → 调 execute() 拿 partial state update
    3. 返这个 update（被 LangGraph merge 进 state）
    4. 无 action 命中 → 返 {}（noop，state 不变）

    任何 trigger / execute 抛异常 → 静默吞掉（动作流是增强能力，挂了不能阻塞主流程）。

    Phase 1: registry 默认空 → 始终 noop，moii 现链路不破
    Phase 2: Q2-Q5 各自注册 ActionDef，开始有实际触发
    """
    if not _ACTION_REGISTRY:
        return {}

    for action in _ACTION_REGISTRY:
        try:
            triggered = await action.trigger(state)
        except Exception as e:
            logger.warning("action %s trigger 异常: %s", action.name, e, exc_info=True)
            continue
        if not triggered:
            continue
        try:
            update = await action.execute(state)
        except Exception as e:
            logger.warning("action %s execute 异常: %s", action.name, e, exc_info=True)
            return {}
        if update is None:
            return {}
        # [陈洪印 review #146 P2 #2] execute 返非 dict 不能进 LangGraph reducer
        # （`sorted(update.keys())` 会抛 AttributeError 穿透节点，违反"动作流挂了不阻塞"）
        if not isinstance(update, dict):
            logger.warning(
                "action %s execute 返非 dict (%s)，drop（契约要求返 dict 或 None）",
                action.name, type(update).__name__,
            )
            return {}
        logger.info("action 触发: %s → update keys=%s", action.name, sorted(update.keys()))
        # 单 action / 单轮：第一个命中即返（不让多个 action 串行 stack 同轮回复）
        # Phase 2 可能改"多 action 并行"，那时再扩
        return update

    return {}
