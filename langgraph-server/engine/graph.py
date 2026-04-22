"""
MOOI v8.1 — 多 Agent 协同编排图

流程:
  intake → router → dispatcher → aggregator → END
                       │
              ┌────────┴─────────┐
              │ 并行分派多个Agent  │
              │ billing_agent    │
              │ fault_agent      │
              │ food_agent       │
              │ game_agent       │
              │ faq_agent        │
              └──────────────────┘

与 v8.0 的区别:
- v8.0: router → planner → executor(工具调用) → responder(LLM生成回复)
  → 单执行器，按计划顺序调工具，最后统一生成回复
- v8.1: router → dispatcher(分派Agent) → aggregator(融合结果)
  → 每个 Agent 有独立的 ReAct 推理循环，自主决定调什么工具、调几次
  → 多意图场景下多个 Agent 并行执行
"""

from __future__ import annotations

from langgraph.graph import END, StateGraph

from core.state import AgentState
from engine.nodes.intake import intake_node
from engine.nodes.router import router_node
from engine.nodes.dispatcher import dispatcher_node
from engine.nodes.aggregator import aggregator_node
from core.middleware import with_logging


def build_graph() -> StateGraph:
    """构建多 Agent 协同编排图"""

    graph = StateGraph(AgentState)

    # ── 添加节点（带日志中���件） ──
    graph.add_node("intake", with_logging("intake")(intake_node))
    graph.add_node("router", with_logging("router")(router_node))
    graph.add_node("dispatcher", with_logging("dispatcher")(dispatcher_node))
    graph.add_node("aggregator", with_logging("aggregator")(aggregator_node))

    # ── 线性边 ──
    graph.set_entry_point("intake")
    graph.add_edge("intake", "router")
    graph.add_edge("router", "dispatcher")
    graph.add_edge("dispatcher", "aggregator")
    graph.add_edge("aggregator", END)

    return graph


# 延迟编译：首次使用时构建，不在 import 时触发（利于测试）
class _LazyGraph:
    """代理对象，首次访问属性时编译图"""
    _instance = None

    def __getattr__(self, name):
        if _LazyGraph._instance is None:
            _LazyGraph._instance = build_graph().compile()
        return getattr(_LazyGraph._instance, name)


compiled_graph = _LazyGraph()
