"""bot8p L3 注入：店长侧 DispatcherConfig（修 review #149 P1.2）。

MOII dispatcher 的 context builder 只塞 paper_id/machine_id/site_id/user_memory（C 端），
bot8p 复用会丢店长侧字段。这里给 bot8p 自己的 context_builder：

- 保留 site_id / paper_id：engine 共用 aggregator/audit 读 site_id 当 store_id，
  agents/base.py 用 site_id+paper_id 做响应缓存 key（丢了会串店）。
- 加店长侧 shop_id / shop_facts，以及 store_id / store_ids / operator_id（M1-T1 操作员
  鉴权接入后由请求入口填，当前为空、前向兼容）。
- 不塞 owner_id 进 agent 上下文：避免店主身份被 LLM 回显（安全 review 2026-05-21）。

auth_gate=None：M1 操作员鉴权（M1-T1, 5/25-5/28）未接，operator_id/store_id 上游未填，
intake.bot8p_auth_level 当前恒返 "unauth"；此时启用 auth_gate 会拒掉所有店长查询。接入
操作员鉴权后再传 bot8p_auth_gate（DispatcherBase 已支持，含 multi 子意图重跑防绕过）。
"""
from typing import Any

from engine.dispatcher_base import DispatcherBase, DispatcherConfig


def build_bot8p_context(state: dict[str, Any]) -> dict[str, Any]:
    return {
        # engine 共用 aggregator/audit + agents/base 缓存 key 依赖（勿删）
        "site_id": state.get("site_id", ""),
        "paper_id": state.get("paper_id", ""),
        # 店长侧上下文（#149 P1.2 核心）
        "shop_id": state.get("shop_id", ""),
        # M3 shop profile 由 IntakeBase.facts_loader 注入到 bot8p_facts（intake_base D10），
        # 不是 shop_facts；故优先取 bot8p_facts，回退 shop_facts（同义占位）。
        # 否则 M3 接 facts_loader 后 dispatcher 读 shop_facts 会读不到注入值（code review 2026-05-21）。
        "shop_facts": state.get("bot8p_facts") or state.get("shop_facts", {}),
        # M1-T1 操作员鉴权接入后填充，当前空、前向兼容
        "store_id": state.get("store_id", ""),
        "store_ids": state.get("store_ids", []),
        "operator_id": state.get("operator_id", ""),
    }


BOT8P_DISPATCHER_CONFIG = DispatcherConfig(
    app="bot8p",
    context_builder=build_bot8p_context,
    # 仅 clarify 是纯模板；knowledge(RAG)/chitchat 是真 skill，必须走 agent。
    # security_denial/negative_feedback 由 router 内部处理，bot8p router 不发这些 intent。
    template_intents=frozenset({"clarify"}),
    # config_modify 写接口未接通（依赖上游 W1-W5），M1 走固定模板，不调 skill。
    blocked_intents={"config_modify": "config_modify_blocked"},
    auth_gate=None,
)

bot8p_dispatcher = DispatcherBase(BOT8P_DISPATCHER_CONFIG)
# build_graph 的 dispatcher_fn 期望 (state)->dict 节点，直接用 bound method。
bot8p_dispatcher_node = bot8p_dispatcher.dispatch
