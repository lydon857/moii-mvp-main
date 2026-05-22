import os
os.environ["BOT8P_CONFIRM_SECRET"] = "test-secret-please-rotate"
from apps.bot8p.confirm_token import issue_confirm_token, verify_confirm_token

def test_issue_verify():
    t, exp = issue_confirm_token(operator_id="op1", store_id="s1",
                                 tool_name="manager.revenue", params={"a": 1})
    info = verify_confirm_token(t, operator_id="op1")
    assert info and info["tool_name"] == "manager.revenue"

def test_issue_verify_no_separator_collision():
    """sig 是随机 32B 可能含 0x2e('.')、msg 的 tool_name 也含 '.'；verify 必须按定长取
    sig，不能 rsplit(b'.')，否则约 12% 的 token 验签失败（CI flaky → 实为真 bug）。"""
    for i in range(300):
        t, _ = issue_confirm_token(operator_id="op1", store_id="s1",
                                   tool_name="manager.revenue", params={"i": i})
        info = verify_confirm_token(t, operator_id="op1")
        assert info is not None and info["tool_name"] == "manager.revenue", f"iter {i} 验签失败"

def test_cross_operator_rejected():
    t, _ = issue_confirm_token(operator_id="op1", store_id="s1", tool_name="x", params={})
    assert verify_confirm_token(t, operator_id="op2") is None

def test_tampered_token_rejected():
    t, _ = issue_confirm_token(operator_id="op1", store_id="s1", tool_name="x", params={"a": 1})
    bad = t[:-2] + "AA"
    assert verify_confirm_token(bad, operator_id="op1") is None

def test_expired_token():
    import apps.bot8p.confirm_token as ct
    ct.TTL_S = -1
    t, _ = issue_confirm_token(operator_id="op1", store_id="s1", tool_name="x", params={})
    assert verify_confirm_token(t, operator_id="op1") is None
    ct.TTL_S = 60

def test_consume_is_async_with_cas_query():
    """B13：consume_confirm_token 存在且为协程（DB CAS 集成测试归 F7 实表切片）"""
    import inspect
    from apps.bot8p.confirm_token import consume_confirm_token
    assert inspect.iscoroutinefunction(consume_confirm_token)

def test_empty_secret_fail_closed():
    """空 BOT8P_CONFIRM_SECRET 必须 fail-closed：拒绝签发/校验，不退化成可伪造空 key HMAC。"""
    import pytest
    import apps.bot8p.confirm_token as ct
    orig = ct._SECRET
    ct._SECRET = b""
    try:
        with pytest.raises(RuntimeError, match="BOT8P_CONFIRM_SECRET"):
            issue_confirm_token(operator_id="op1", store_id="s1", tool_name="x", params={})
        with pytest.raises(RuntimeError, match="BOT8P_CONFIRM_SECRET"):
            verify_confirm_token("anything", operator_id="op1")
    finally:
        ct._SECRET = orig
