"""[F6 / D2 + D3] state schema cleanup 单测。

验证：
- AgentState alias 已删（core.state 不再 export）
- Bot8pState 扩 8 字段（D3）
- BaseState 加 last_clarify_query（J1）
- last_skill_params TypedDict 4 字段锁定

运行：
    cd langgraph-server
    python -m pytest tests/test_state_f6_cleanup.py -v
"""

from __future__ import annotations

import pytest


# ── F6 / D2: AgentState alias 已删 ────────────────────


def test_agentstate_alias_removed():
    """[F6 / D2] AgentState = MoiiState 别名已删，core.state 不再 export"""
    import core.state as st
    assert not hasattr(st, "AgentState"), \
        "AgentState 别名应该已删（F6 cleanup），仍存在说明未完成迁移"


def test_moiistate_still_exported():
    """MoiiState 仍可用（engine nodes 现用此）"""
    from core.state import MoiiState
    annotations = MoiiState.__annotations__
    # MoiiState 含 paper_id / machine_id / site_id（moii 顾客视角字段）
    assert "paper_id" in annotations
    assert "machine_id" in annotations
    assert "site_id" in annotations


# ── F6 / J1: BaseState 加 last_clarify_query ─────────


def test_basestate_has_last_clarify_query():
    """[F6 / J1 / 5-vip §B] BaseState 加 last_clarify_query 字段"""
    from core.state import BaseState
    assert "last_clarify_query" in BaseState.__annotations__
    # state.py 用 `from __future__ import annotations`，annotation 是 ForwardRef str
    ann = BaseState.__annotations__["last_clarify_query"]
    assert "str" in str(ann), f"expected str annotation, got {ann!r}"


# ── F6 / D3: Bot8pState 扩 8 字段 ────────────────────


def test_bot8pstate_has_8_new_fields():
    """[F6 / D3] Bot8pState 扩 8 字段（架构 v1.1 §2.4 / PRD §14.1.1）"""
    from core.state import Bot8pState
    annotations = Bot8pState.__annotations__

    expected_new_fields = [
        "operator_id",      # M1-T1 auth_operator 写入
        "store_id",         # 当前 store
        "store_ids",        # operator 可访问的店铺列表
        "last_intent",      # 上一轮路由意图（J1）
        "last_query",       # 上一轮 user query（J1）
        "last_skill_params",  # D3 锁 4 字段
        "last_clarify_query",  # J6b sticky_intent
        "recent_turns",     # J6b 多轮 clarify 上下文
    ]
    missing = [f for f in expected_new_fields if f not in annotations]
    assert not missing, f"Bot8pState 缺 D3 新字段: {missing}"


def test_bot8pstate_has_session_reuse_fields():
    """[mypy P0] Bot8pState 必须声明 main.py initial_state 写入的会话字段。

    main.py:404/567 往 initial_state: Bot8pState 写 machine_id/user_name/user_memory，
    但 state_schema=Bot8pState 后 LangGraph 只为 schema 声明的字段建 channel，
    未声明的字段在 reducer merge 时被 drop（同 BaseState 历次 review 教训）。
    这 3 个字段被 engine/nodes（dispatcher/intake/planner/responder/aggregator）读取，
    故必须在 Bot8pState 显式声明。
    """
    from core.state import Bot8pState
    annotations = Bot8pState.__annotations__
    expected = ["machine_id", "user_name", "user_memory"]
    missing = [f for f in expected if f not in annotations]
    assert not missing, f"Bot8pState 缺会话复用字段（会被 LangGraph drop）: {missing}"


def test_bot8pstate_inherits_base_fields():
    """Bot8pState 继承 BaseState 后 messages / conversation_id 等仍可用"""
    from core.state import Bot8pState
    annotations = Bot8pState.__annotations__
    # 不显式声明但应继承自 BaseState
    # TypedDict 的 inherit 是 union，annotations 包含父类的
    base_fields = ["messages", "conversation_id", "auth_level", "intent", "last_intent"]
    for f in base_fields:
        assert f in annotations, f"Bot8pState 应继承 BaseState.{f}"


# ── D3: LastSkillParams TypedDict 4 字段锁定 ─────────


def test_last_skill_params_has_4_locked_fields():
    """[D3 / 架构 v1.1 §2.4] LastSkillParams 锁 4 字段"""
    from core.state import LastSkillParams
    annotations = LastSkillParams.__annotations__
    expected = {"time_range", "sku", "operator_id_filter", "page_anchor"}
    assert set(annotations.keys()) == expected, \
        f"LastSkillParams 必须正好 4 字段，得到 {set(annotations.keys())}"


def test_time_range_and_page_anchor_are_typed_dicts():
    """嵌套 TypedDict 都定义了（ISO-8601 字符串字段）"""
    from core.state import TimeRange, PageAnchor
    assert "start" in TimeRange.__annotations__
    assert "end" in TimeRange.__annotations__
    assert "cursor" in PageAnchor.__annotations__
    assert "page" in PageAnchor.__annotations__


# ── F6 / D2: 别名删后所有 engine nodes 仍可 import ────


def test_engine_nodes_import_moiistate():
    """engine/nodes/* 应该 import MoiiState（而不是 AgentState alias）"""
    from engine.nodes.intake import intake_node  # noqa
    from engine.nodes.router import router_node  # noqa
    from engine.nodes.dispatcher import dispatcher_node  # noqa
    from engine.nodes.aggregator import aggregator_node  # noqa
    from engine.nodes.executor import executor_node  # noqa
    from engine.nodes.planner import planner_node  # noqa
    from engine.nodes.responder import responder_node  # noqa
    # import 成功即说明没有 ImportError（AgentState 没定义但 nodes 用 MoiiState）


def test_engine_graph_imports_moiistate():
    """engine/graph.py 应该用 MoiiState 构造 StateGraph"""
    from engine.graph import build_graph
    g = build_graph()
    assert g is not None  # 不抛 ImportError


# ── J1: session_store PERSIST_FIELDS 含 last_clarify_query ────


def test_persist_fields_includes_last_clarify_query():
    """[F6 / J1] PERSIST_FIELDS 必须含 last_clarify_query"""
    from memory.session_store import PERSIST_FIELDS
    assert "last_clarify_query" in PERSIST_FIELDS["bot8p"], \
        "F6 / J1 要求 PERSIST_FIELDS 含 last_clarify_query"
    assert "last_intent" in PERSIST_FIELDS["bot8p"]  # 共有字段，moii/bot8p 都在
