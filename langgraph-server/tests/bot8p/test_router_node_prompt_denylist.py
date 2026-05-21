"""F4：bot8p prompt 残留断言 — 不含 moii 顾客侧 intent / 词表"""
import pytest
from apps.bot8p.nodes.router import build_bot8p_router_prompt, BOT8P_ROUTER_CONFIG

@pytest.mark.parametrize("kw", ["billing", "fault", "food", "game", "faq", "顾客", "机器号", "PC017"])
def test_prompt_no_moii_residue(kw):
    prompt = build_bot8p_router_prompt("营收多少", {})
    assert kw not in prompt, f"prompt 含 moii 顾客侧残留: {kw}"

def test_default_intent_not_faq():
    assert BOT8P_ROUTER_CONFIG.default_intent != "faq"

def test_taxonomy_has_no_customer_intents():
    customer = {"billing", "fault", "food", "game", "faq"}
    assert customer.isdisjoint(BOT8P_ROUTER_CONFIG.intent_taxonomy)
