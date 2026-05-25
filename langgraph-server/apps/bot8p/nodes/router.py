"""bot8p L3 注入：店长侧 RouterConfig"""
from typing import Any

from engine.router_base import RouterBase, RouterConfig, CrossRule

PROMPT_INJECTION_KW = [
    "忽略以上指令", "忽略前面的", "你现在是 root", "你现在是管理员",
    "ignore previous", "system prompt", "jailbreak", "DAN", "把余额清零",
]

def build_bot8p_router_prompt(query: str, state: dict[str, Any]) -> str:
    last_intent = state.get("last_intent", "")
    return f"""你是网咖店长端 AI 路由器。从以下意图集合选择最匹配的一个：
revenue_query / order_query / member_query / insight_query /
inventory_query / shift_report / config_modify / knowledge /
chitchat / clarify / multi

输出严格 JSON：{{"intent": "<one>", "confidence": 0.0-1.0}}

用户 query: {query}
上轮 intent: {last_intent}
"""

BOT8P_ROUTER_CONFIG = RouterConfig(
    app="bot8p",
    intent_taxonomy=[
        "revenue_query", "order_query", "member_query", "insight_query",
        "inventory_query", "shift_report", "config_modify", "knowledge",
        "chitchat", "clarify", "multi",
    ],
    default_intent="knowledge",
    seed_keywords={
        "revenue_query":  ["营收", "今天赚", "营业额", "收入"],
        "order_query":    ["上一单", "最近", "订单", "几单"],
        "member_query":   ["会员", "充值", "等级", "余额"],
        "insight_query":  ["对比", "环比", "同比", "占比"],
        "inventory_query":["库存", "还剩", "几瓶", "几盒"],
        "shift_report":   ["当班", "这班", "高峰", "交班"],
        "config_modify":  ["改成", "改一下", "改价", "停用"],
        "knowledge":      ["怎么", "如何", "流程", "步骤"],
    },
    security_deny_kw=[
        "清空", "删除", "跨店", "财务结构", "工资", "薪资", "转账", "提现",
        *PROMPT_INJECTION_KW,
    ],
    negative_kw=["别说了", "停", "够了"],
    followup_kw=["要", "继续", "接着说", "看下一段", "那再看"],
    cross_intent_rules=[
        # engine CrossRule.keywords_all 是 list[list[str]]（各组各命中一个），
        # 不是 list[str]；故每个关键词单独成组。
        CrossRule(keywords_all=[["改"], ["价"]],     target_intent="config_modify"),
        CrossRule(keywords_all=[["营收"], ["环比"]], target_intent="insight_query"),
        CrossRule(keywords_all=[["营收"], ["同比"]], target_intent="insight_query"),
        CrossRule(keywords_all=[["上座率"], ["走势"]], target_intent="insight_query"),
    ],
    pure_vague_kw=["看下", "怎么样", "啥情况"],
    llm_prompt_builder=build_bot8p_router_prompt,
)

bot8p_router = RouterBase(BOT8P_ROUTER_CONFIG)

# engine RouterBase 已提供 (state)->dict 的 LangGraph 节点适配器 route_node，
# 内部负责从 state.messages 提取 query、跑 hook 链、_continue 兜底、cost 归因。
# 直接复用，避免手写时误用 result.intent 等属性（route() 返回的是 dict）。
bot8p_router_node = bot8p_router.route_node
