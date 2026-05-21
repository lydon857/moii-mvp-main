"""
MOOI v8.2 — 多 Agent 协同编排图（含 L4 action_flow）

流程:
  intake → router → action_flow → dispatcher → aggregator → END
                        ↑
                  [Q1 / L4] 嗅探上下文 + 决定是否插入主动动作
                            registry 空时 noop，moii 现路径不破

与 v8.1 的区别:
- v8.1: intake → router → dispatcher → aggregator
- v8.2: 加 action_flow 节点（task:MOII-320）
  - Phase 1 (本 PR): registry 空，节点 noop
  - Phase 2 (Q2-Q5): 注册 ActionDef 后开始主动推送
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from langgraph.graph import END, StateGraph

from core.state import MoiiState
from engine.action_flow import action_flow_node as _default_action_flow_node
from engine.nodes.intake import intake_node as _default_intake_node
from engine.nodes.router import router_node as _default_router_node
from engine.nodes.dispatcher import dispatcher_node as _default_dispatcher_node
from engine.nodes.aggregator import aggregator_node as _default_aggregator_node
from core.middleware import with_logging

# Node 函数签名：接 state dict，返回 partial state dict
NodeFn = Callable[[MoiiState], Awaitable[dict[str, Any]]]


def build_graph(
    *,
    router_fn: NodeFn | None = None,
    intake_fn: NodeFn | None = None,
    dispatcher_fn: NodeFn | None = None,
    aggregator_fn: NodeFn | None = None,
    action_flow_fn: NodeFn | None = None,
    state_schema: type | None = None,
) -> StateGraph:
    """构建多 Agent 协同编排图（v8.2 含 action_flow）。

    [F3 / 架构 v1.1 D11] 改为参数注入，删 module-level globals（避免
    pytest matrix 同进程切 app 时污染）。

    - 默认 None: 用 engine.nodes.{intake,router,dispatcher,aggregator} +
      engine.action_flow 现有实现（moii 路径，向后兼容）
    - bot8p / 未来 moii L3：lifespan 显式构造自己的节点（RouterBase / IntakeBase
      实例化 + bot8p 专属 dispatcher / aggregator / action_flow），传给 build_graph

    Args:
        router_fn: 自定义 router 节点；None → engine.nodes.router.router_node
        intake_fn: 自定义 intake 节点；None → engine.nodes.intake.intake_node
        dispatcher_fn: 自定义 dispatcher 节点；None → engine.nodes.dispatcher.dispatcher_node
            **bot8p 必须传**自己的 dispatcher：当前 MOII dispatcher 只构造 paper_id /
            machine_id / site_id / user_memory，会丢 shop_id / owner_id /
            bot8p_facts / shop_facts（陈洪印 review #143 P1 修 2026-05-20）
        aggregator_fn: 自定义 aggregator 节点；None → engine.nodes.aggregator.aggregator_node
        action_flow_fn: 自定义 action_flow 节点；None → engine.action_flow.action_flow_node
            [Q1 / MOII-320] bot8p 或测试场景可注入自己的 action_flow（或显式
            注入 noop 关闭该节点）。registry 空时默认实现也是 noop。
        state_schema: 自定义 state TypedDict 类；None → MoiiState
            bot8p 调用方应传 Bot8pState，否则 LangGraph 只为 MoiiState 字段建
            channel，shop_id / owner_id / shop_facts 等 bot8p 专属字段被 drop

    Returns:
        StateGraph: 未 compile 的状态图，caller 自己 .compile()
    """
    router = router_fn or _default_router_node
    intake = intake_fn or _default_intake_node
    dispatcher = dispatcher_fn or _default_dispatcher_node
    aggregator = aggregator_fn or _default_aggregator_node
    action_flow = action_flow_fn or _default_action_flow_node
    schema = state_schema if state_schema is not None else MoiiState

    graph = StateGraph(schema)

    # ── 添加节点（带日志中间件） ──
    graph.add_node("intake", with_logging("intake")(intake))
    graph.add_node("router", with_logging("router")(router))
    graph.add_node("action_flow", with_logging("action_flow")(action_flow))
    graph.add_node("dispatcher", with_logging("dispatcher")(dispatcher))
    graph.add_node("aggregator", with_logging("aggregator")(aggregator))

    # ── 线性边 ──
    graph.set_entry_point("intake")
    graph.add_edge("intake", "router")
    graph.add_edge("router", "action_flow")  # [Q1] 插入 action_flow 节点
    graph.add_edge("action_flow", "dispatcher")
    graph.add_edge("dispatcher", "aggregator")
    graph.add_edge("aggregator", END)

    return graph


# 延迟编译：首次使用时构建，不在 import 时触发（利于测试）
class _LazyGraph:
    """代理对象，首次访问属性时编译图（用 build_graph 默认节点 = moii 路径）。

    [架构 v1.1 D11] 想用 bot8p / 非默认节点的调用方应该**直接调
    build_graph(router_fn=..., intake_fn=...).compile()** 自己持引用，
    不要走全局 compiled_graph 单例。
    """
    _instance = None

    def __getattr__(self, name):
        if _LazyGraph._instance is None:
            _LazyGraph._instance = build_graph().compile()
        return getattr(_LazyGraph._instance, name)


compiled_graph = _LazyGraph()
