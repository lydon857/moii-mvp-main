"""T1 修复：responder 实际拿到 tool_results（v8.1 图无 executor，结果在 agent_results）
+ 数字幻觉校验整数精确比较（修 .4g 精度坍塌）+ 上游 {code,msg,data} 包裹剥离（PR156 P1）。

背景：v8.1 bot8p 图 intake→router→action_flow→dispatcher→aggregator→END 无 executor 节点，
state["tool_results"] 恒为 []；工具结果在 agent_results[].result.tool_calls，每条
{"tool", "args", "result": {"success", "data": <handler 返回>}}。manager/order 工具
handler 返回上游包裹 {code,msg,data}，collect_tool_results 剥一层把业务内层交给 schema。
"""
import pytest
from apps.bot8p.responder import (
    collect_tool_results,
    validate_tool_outputs,
    validate_numbers,
    responder_post_hook,
)


def _agent_results_with(tool, handler_ret):
    """模拟真实链路：handler_ret 是工具 handler 的返回值（manager/order 为上游包裹）。"""
    return [{"intent": "x", "result": {"answer": "", "success": True,
                                       "tool_calls": [{"tool": tool, "args": {}, "result": {"success": True, "data": handler_ret}}]}}]


def _wrap(inner):
    """造一个上游包裹 {code,msg,data:inner}。"""
    return {"code": 200, "msg": "ok", "data": inner}


# ── collect_tool_results 抽取 + 剥包裹 ─────────────────────────

def test_collect_unwraps_upstream_envelope():
    """manager 工具的 {code,msg,data} 包裹被剥掉，data 直接是业务内层。"""
    inner = {"total_member_count": 3, "new_member_count": 1, "levels": []}
    ar = _agent_results_with("manager.member_levels", _wrap(inner))
    out = collect_tool_results(ar)
    assert out == [{"tool": "manager.member_levels", "data": inner}]


def test_collect_leaves_non_enveloped_payload_intact():
    """knowledge.retrieve 无 code/data 签名 → 原样保留，不误剥。"""
    inner = {"chunks": [{"content": "x", "score": 1.0, "source": "a.md"}], "total": 1}
    ar = _agent_results_with("knowledge.retrieve", inner)
    out = collect_tool_results(ar)
    assert out == [{"tool": "knowledge.retrieve", "data": inner}]


def test_collect_handles_empty_and_missing():
    assert collect_tool_results([]) == []
    assert collect_tool_results(None) == []
    assert collect_tool_results([{"intent": "x"}]) == []  # 无 result/tool_calls


def test_collect_null_upstream_data_unwrapped_to_none():
    """上游 data:null（无数据）剥后为 None。"""
    ar = _agent_results_with("manager.shift", {"code": 200, "msg": "无班次", "data": None})
    out = collect_tool_results(ar)
    assert out == [{"tool": "manager.shift", "data": None}]


def test_collect_feeds_validate_outputs_bad_shape():
    """坏形态工具结果经 collect → validate_tool_outputs 应判失败（schema 守卫的真实通路）。"""
    ar = _agent_results_with("manager.member_levels", _wrap({"wrong": 1}))
    assert validate_tool_outputs(collect_tool_results(ar)) is False


def test_collect_feeds_validate_outputs_good_real_shape():
    """真实包裹的正常返回经 collect → validate 应通过（修 PR156 P1 误杀）。"""
    inner = {"total_member_count": 3, "new_member_count": 1,
             "levels": [{"account_level": 1, "level_name": "金"}]}
    ar = _agent_results_with("manager.member_levels", _wrap(inner))
    assert validate_tool_outputs(collect_tool_results(ar)) is True


@pytest.mark.asyncio
async def test_post_hook_replaces_on_bad_shape_via_collected_results():
    ar = _agent_results_with("manager.member_levels", _wrap({"wrong": 1}))
    state = {"intent": "member_query", "response": "共 3 个等级",
             "tool_results": collect_tool_results(ar)}
    out = await responder_post_hook(state)
    assert out["response"] == "数据格式异常，请稍后再试。"


@pytest.mark.asyncio
async def test_post_hook_passes_real_shape_unchanged():
    """真实正常返回不应被 schema 误杀；response 透传（无 PII、无数字幻觉时）。"""
    inner = {"total_member_count": 3, "new_member_count": 1,
             "levels": [{"account_level": 1, "level_name": "金", "total_member_count": 3}]}
    ar = _agent_results_with("manager.member_levels", _wrap(inner))
    state = {"intent": "member_query", "response": "当前共 3 名会员",
             "tool_results": collect_tool_results(ar)}
    out = await responder_post_hook(state)
    assert out["response"] == "当前共 3 名会员"


# ── 数字幻觉校验（整数精确比较，修 .4g 精度坍塌）────────────────

def test_validate_numbers_integer_exact_no_precision_collapse():
    """修 .4g：12345 与 12340 不应被当成同一个数（旧 .4g 都坍塌成 1.234e+04）。"""
    # reply 报 12345，但工具数据只有 12340 → 必须判为不一致
    assert validate_numbers("营收 12345 元", [{"tool": "manager.revenue", "data": {"sales_amount": 12340}}]) is False
    # reply 报 12345，工具数据正含 12345 → 一致
    assert validate_numbers("营收 12345 元", [{"tool": "manager.revenue", "data": {"sales_amount": 12345}}]) is True


def test_validate_numbers_thousands_separator_match():
    assert validate_numbers("营收 1,234 元", [{"tool": "manager.revenue", "data": {"sales_amount": 1234}}]) is True


def test_validate_numbers_reads_unwrapped_inner_data():
    """剥包裹后数字校验只看业务内层；reply 里的金额能在内层 data 命中。"""
    inner = {"total_recharge_amount": 500000,
             "rankings": [{"rank": 1, "user_id": 1, "user_name": "A", "recharge_amount": 300000}]}
    assert validate_numbers("第一名充值 300000 分", [{"tool": "manager.recharge_rank", "data": inner}]) is True


def test_validate_numbers_empty_reply_short_circuit():
    assert validate_numbers("没有数字", [{"tool": "x", "data": {}}]) is True
