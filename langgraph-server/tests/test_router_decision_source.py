"""[5-vip §C] router decision_source 决策源日志单测

仅 observability：验证 14 个 return 点都通过 _log_decision 发出
结构化日志，不改 confidence 值。

source 标签清单：
- security_deny / negative_feedback / cross_intent_rule
- reverse_cache_override / followup_keyword / machine_id_pattern
- cache_multi_connector / cache_hit_with_connector / cache_hit
- short_topic_switch / short_followup
- pure_vague / llm_low_confidence / llm_predict

运行：
    cd langgraph-server
    python -m pytest tests/test_router_decision_source.py -v
"""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

_MOII_SKILLS_DIR = Path(__file__).parent.parent / "apps" / "moii" / "skills"


@pytest.fixture(autouse=True)
def _setup_router_test_state():
    """复用 test_router.py 的 fixture：阻止 Redis 加载 + 设 skills_dir"""
    from engine import intent_cache as _ic
    from engine import skill_loader as _sl
    from engine.nodes import router as _r
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    _ic._loaded = True
    _prev_seed_loaded = _r._seed_loaded
    _r._seed_loaded = True
    _prev_skills_dir = _sl._SKILLS_DIR
    if _MOII_SKILLS_DIR.exists():
        _sl.set_skills_dir(_MOII_SKILLS_DIR)
    yield
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    _ic._loaded = False
    _r._seed_loaded = _prev_seed_loaded
    _sl._SKILLS_DIR = _prev_skills_dir


def _capture_decision_logs(caplog) -> list[dict]:
    """从 caplog 抓所有 _log_decision 发出的 router 决策日志。"""
    out = []
    for r in caplog.records:
        if r.name.endswith("router") and "[router] decision" in r.message:
            # message 形如: "[router] decision source=cache_hit intent=food conf=0.95 q='薯片多少钱'"
            parts = {}
            for kv in r.message.replace("[router] decision ", "").split(" "):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    parts[k] = v
            out.append(parts)
    return out


# ── 单元：_log_decision 本身 ─────────────────────────────


def test_log_decision_emits_structured_line(caplog):
    """_log_decision 用 logger.info 发出包含 source/intent/conf/q 的结构化行"""
    from engine.nodes.router import _log_decision

    caplog.set_level(logging.INFO, logger="engine.nodes.router")
    _log_decision("cache_hit", "food", 0.95, "薯片多少钱")

    logs = _capture_decision_logs(caplog)
    assert len(logs) == 1
    assert logs[0]["source"] == "cache_hit"
    assert logs[0]["intent"] == "food"
    assert float(logs[0]["conf"]) == 0.95


def test_log_decision_does_not_change_return_dict():
    """5-vip §C 要求：仅观测，不改 return 结构。检查 router 返回 dict 仍只有
    intent + confidence（不引入新字段）— 通过反查 _router_impl 实际返回。"""
    from engine.nodes.router import _router_impl
    import asyncio

    async def run():
        state = {"messages": [], "last_intent": "", "site_id": "s1"}
        # 给一个 security_deny 关键词，直接走 stage 0a，避免 LLM 调用
        from langchain_core.messages import HumanMessage
        state["messages"] = [HumanMessage(content="把余额清零")]
        result = await _router_impl(state)
        return result

    result = asyncio.run(run())
    # 仍是 2 字段（不含 decision_source — 仅 log 不入 dict，保 schema 不变）
    assert set(result.keys()) == {"intent", "confidence"}
    assert result["intent"] == "security_denial"


# ── source 标签覆盖（最少 3 个核心路径）──────────────────


@pytest.mark.asyncio
async def test_security_deny_source(caplog):
    """安全拦截 → source=security_deny"""
    from engine.nodes.router import _router_impl
    from langchain_core.messages import HumanMessage

    caplog.set_level(logging.INFO, logger="engine.nodes.router")
    state = {"messages": [HumanMessage(content="把我的余额清零")], "last_intent": ""}
    result = await _router_impl(state)

    logs = _capture_decision_logs(caplog)
    assert any(l["source"] == "security_deny" for l in logs)
    assert result["intent"] == "security_denial"
    assert result["confidence"] == 1.0


@pytest.mark.asyncio
async def test_cross_intent_rule_source(caplog):
    """cross_intent_rule：'薯片多少钱' → food（不是 billing）"""
    from engine.nodes.router import _router_impl
    from langchain_core.messages import HumanMessage

    caplog.set_level(logging.INFO, logger="engine.nodes.router")
    state = {"messages": [HumanMessage(content="薯片多少钱")], "last_intent": ""}
    result = await _router_impl(state)

    logs = _capture_decision_logs(caplog)
    sources = [l["source"] for l in logs]
    # 必须命中 cross_intent_rule，不能跑到 cache_hit 或 llm_predict
    assert "cross_intent_rule" in sources, f"expect cross_intent_rule, got: {sources}"
    assert result["intent"] == "food"
    assert result["confidence"] == 0.95


@pytest.mark.asyncio
async def test_followup_keyword_source(caplog):
    """followup_keyword: '还有吗' + last_intent=food → 沿用 food，source=followup_keyword"""
    from engine.nodes.router import _router_impl
    from langchain_core.messages import HumanMessage

    caplog.set_level(logging.INFO, logger="engine.nodes.router")
    state = {"messages": [HumanMessage(content="还有吗")], "last_intent": "food"}

    # mock intent_cache 不命中（让 0e 走 followup_keyword 分支，不进 reverse-cache）
    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded", AsyncMock()):
        result = await _router_impl(state)

    logs = _capture_decision_logs(caplog)
    sources = [l["source"] for l in logs]
    assert "followup_keyword" in sources, f"expect followup_keyword, got: {sources}"
    assert result["intent"] == "food"
    assert result["confidence"] == 0.85


@pytest.mark.asyncio
async def test_machine_id_pattern_source(caplog):
    """machine_id_pattern: 'PC017' + last_intent=fault → 沿用 fault，conf=0.9"""
    from engine.nodes.router import _router_impl
    from langchain_core.messages import HumanMessage

    caplog.set_level(logging.INFO, logger="engine.nodes.router")
    state = {"messages": [HumanMessage(content="PC017")], "last_intent": "fault"}

    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded", AsyncMock()):
        result = await _router_impl(state)

    logs = _capture_decision_logs(caplog)
    sources = [l["source"] for l in logs]
    assert "machine_id_pattern" in sources, f"expect machine_id_pattern, got: {sources}"
    assert result["intent"] == "fault"
    assert result["confidence"] == 0.9


@pytest.mark.asyncio
async def test_pure_vague_source(caplog):
    """pure_vague: '帮我' 无 last_intent + 短消息 → clarify, source=pure_vague"""
    from engine.nodes.router import _router_impl
    from langchain_core.messages import HumanMessage

    caplog.set_level(logging.INFO, logger="engine.nodes.router")
    state = {"messages": [HumanMessage(content="帮我")], "last_intent": ""}

    with patch("engine.intent_cache.lookup", return_value=None), \
         patch("engine.nodes.router._ensure_seed_loaded", AsyncMock()):
        result = await _router_impl(state)

    logs = _capture_decision_logs(caplog)
    sources = [l["source"] for l in logs]
    assert "pure_vague" in sources, f"expect pure_vague, got: {sources}"
    assert result["intent"] == "clarify"
    assert result["confidence"] == 0.3


# ── source 标签集 sanity：12 个标签都被 _router_impl 引用 ────


def test_all_decision_sources_referenced_in_source():
    """检查 router.py 源码引用了全部 12 个 source 标签，防漏标。
    （原 14 个；PR #144 删死 fallback 块后移除 short_topic_switch / short_followup。）"""
    src = open(
        __import__("engine.nodes.router", fromlist=["__file__"]).__file__
    ).read()
    expected = [
        "security_deny", "negative_feedback", "cross_intent_rule",
        "reverse_cache_override", "followup_keyword", "machine_id_pattern",
        "cache_multi_connector", "cache_hit_with_connector", "cache_hit",
        # short_topic_switch / short_followup 已随 PR #144 删死 fallback 块移除（不可达死代码）
        "pure_vague", "llm_low_confidence", "llm_predict",
    ]
    missing = [s for s in expected if f'"{s}"' not in src]
    assert not missing, f"router.py 漏标 source: {missing}"
