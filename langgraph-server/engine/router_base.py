"""[F3] router 节点抽象基类 — 跨 app 共享层。

5-vip 根因 1："bot8p 跑 moii 的 router"。修复路径（架构 v1.1 D1 / D12）：
- L1 base（本文件）：纯抽象，不含任何业务词表 / cross-rule / 顾客视角 few-shot
- L3 注入（apps/bot8p/nodes/router.py、apps/moii/nodes/router.py 可选）：
  实例化 RouterBase + 传入 app-specific 的 RouterConfig

架构 v1.1 D1：纯 Strategy 模式 — 所有 stage hook 以 Callable 形式挂在
RouterConfig 上，不再保留 `async def _stageX` method-override 形态。

Phase 1（本 PR）：仅定义 base 类 + 字段契约；不强制 moii 立即迁移
（保 moii 现 engine/nodes/router.py 路径稳定，等 bot8p 用上 base 验证
稳定后 Phase 2 再考虑 moii 也走 base）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

# 类型别名
JsonScalar = str | int | float | bool | None
BaseState = dict[str, Any]
RouterResult = dict[str, Any]  # {"intent": str, "confidence": float, ...}

# 系统级 intent — 所有 app 共享（不在 app-specific taxonomy 内但合法）
# 包括安全 / 负反馈 / 兜底 / 多意图 / 纠正
# （陈洪印 review #143 P1 #2 修 2026-05-20：所有 hook/fallback 返回的 intent
# 必须 ∈ taxonomy ∪ SYSTEM_INTENTS，防 bot8p 误跑 MOII intent）
SYSTEM_INTENTS: frozenset[str] = frozenset({
    "security_denial",
    "negative_feedback",
    "clarify",
    "multi",
    "out_of_scope",
})


@dataclass(frozen=True)
class CrossRule:
    """交叉意图规则：keywords_all 各组关键词都至少命中一个 → target_intent。

    例（bot8p）：CrossRule(keywords_all=[["改"], ["价"]], target_intent="config_modify")
    例（moii）：CrossRule(keywords_all=[["薯片","可乐"], ["多少钱","价格"]], target_intent="food")
    """
    keywords_all: list[list[str]]
    target_intent: str


@dataclass
class RouterConfig:
    """L3 应用通过 `RouterBase(config)` 注入的配置。

    L1 base 不内置任何业务词表 / cross-rule / 顾客视角 few-shot；全部由
    L3 应用层传入。Phase 1 字段集（按需扩，不要一次塞太多）：

    必填：
    - app: "moii" | "bot8p" — 用于日志归因 + namespace 隔离
    - intent_taxonomy: 当前 app 支持的意图列表（路由结果必须 ∈ 此集合）
    - default_intent: 兜底意图（LLM 返回不在 taxonomy 时用）
    - seed_keywords: {intent: [kw, ...]} — 启动期 seed cache，避免空 cache 走全 LLM
    - llm_prompt_builder: (query, state) → str — 拼 LLM 路由 prompt

    可选 stage hook（全部 Callable，纯 Strategy）：
    - security_deny_hook: (query) → RouterResult | None
    - negative_hook: (query) → RouterResult | None
    - correction_hook: (query, state) → RouterResult | None
    - cross_rules_hook: (query) → RouterResult | None
    - followup_hook: (query, state) → RouterResult | None

    数值阈值：
    - confidence_threshold: 低于此值且无 last_intent → clarify
    - confidence_learn_threshold: 高于此值才学 keyword 到 cache
    """
    app: str
    intent_taxonomy: list[str]
    default_intent: str
    seed_keywords: dict[str, list[str]] = field(default_factory=dict)
    security_deny_kw: list[str] = field(default_factory=list)
    negative_kw: list[str] = field(default_factory=list)
    followup_kw: list[str] = field(default_factory=list)
    cross_intent_rules: list[CrossRule] = field(default_factory=list)
    pure_vague_kw: list[str] = field(default_factory=list)
    confidence_threshold: float = 0.7
    confidence_learn_threshold: float = 0.8

    # 必填 Callable：L3 必须提供拼 LLM prompt 的函数
    # **base 不直接调用此函数**（陈洪印 review #143 P2 #2 说明 2026-05-20）—
    # base.route() 只跑 hook 链。本字段是给 L3 的 `cache_llm_fallback` 内部使用
    # （fallback 调 LLM 分类时拼 prompt 用），Phase 1 base 仅做契约预留。
    llm_prompt_builder: Callable[[str, BaseState], str] | None = None

    # 可选 stage hook（None 时走 base 的默认行为，由 base 字段构造）
    security_deny_hook: Callable[[str], Awaitable[RouterResult | None]] | None = None
    negative_hook: Callable[[str], Awaitable[RouterResult | None]] | None = None
    correction_hook: Callable[[str, BaseState], Awaitable[RouterResult | None]] | None = None
    cross_rules_hook: Callable[[str], Awaitable[RouterResult | None]] | None = None
    followup_hook: Callable[[str, BaseState], Awaitable[RouterResult | None]] | None = None

    # cache + LLM 分类 fallback（route_node 用 — Codex P2-5 修）
    # base 跑完所有 hook 全 None 时，调用此 fallback 拿 final result（cache lookup +
    # LLM 兜底）。L3 必须提供，否则 route_node 走 default_intent 兜底（dispatcher
    # 不会拿到空 intent）。
    cache_llm_fallback: Callable[[str, BaseState], Awaitable[RouterResult]] | None = None


class RouterBase:
    """跨 app 共享的 router 节点骨架（架构 v1.1 D1 纯 Strategy）。

    使用：
        config = RouterConfig(
            app="bot8p",
            intent_taxonomy=["revenue_query", "order_query", ...],
            default_intent="knowledge",
            seed_keywords={...},
            llm_prompt_builder=build_bot8p_router_prompt,
        )
        bot8p_router = RouterBase(config)
        # lifespan: build_graph(router_fn=bot8p_router.route_node, intake_fn=...)

    Phase 1 边界：base 仅提供**结构**（config 校验 + stage 执行框架），
    具体的 stage 0a~0f 实现仍由 L3 在 hook / config field 里提供。
    Phase 2 才把 stage 0a~0f 默认实现下沉到 base（如果发现 moii 和 bot8p
    可共享）。
    """

    def __init__(self, config: RouterConfig) -> None:
        if config.app not in ("moii", "bot8p"):
            raise ValueError(
                f"RouterConfig.app 必须是 'moii' 或 'bot8p'，得到 {config.app!r}"
            )
        if not config.intent_taxonomy:
            raise ValueError("RouterConfig.intent_taxonomy 不能为空")
        if config.default_intent not in config.intent_taxonomy:
            raise ValueError(
                f"default_intent={config.default_intent!r} 不在 intent_taxonomy 里"
            )
        if config.llm_prompt_builder is None:
            raise ValueError(
                "RouterConfig.llm_prompt_builder 必填（L3 必须提供 LLM 路由 prompt 构造函数）"
            )
        self.config = config

    def _validate_intent(self, result: RouterResult, source: str) -> RouterResult:
        """[陈洪印 review #143 P1 #2] 校验 hook/fallback 返回 intent ∈ taxonomy ∪ SYSTEM_INTENTS。

        非法 intent → 降级到 default_intent + confidence 不变（保 dispatcher 拿到
        合法 intent，不让 bot8p 误跑 moii intent / moii 跑 bot8p intent）。
        记 warning log 便于追踪 caller bug。

        result 含 _continue=True 时跳过校验（让 route_node 走 fallback 路径再校）。
        """
        if result.get("_continue"):
            return result
        intent = result.get("intent", "")
        if intent and intent not in self.config.intent_taxonomy and intent not in SYSTEM_INTENTS:
            import logging
            logging.getLogger(__name__).warning(
                "[router] hook 返回非法 intent %r (source=%s, app=%s)，降级到 default_intent=%s",
                intent, source, self.config.app, self.config.default_intent,
            )
            return {
                "intent": self.config.default_intent,
                "confidence": result.get("confidence", self.config.confidence_threshold),
            }
        return result

    async def route(self, query: str, state: BaseState) -> RouterResult:
        """主入口：按 stage 顺序执行，第一个返非 None 的 hook 胜出。

        Stage 顺序（按 hook 优先级，从最严格到兜底）：
        1. security_deny_hook   — 安全拦截（最优先）
        2. negative_hook        — 负反馈检测
        3. correction_hook      — 纠正意图（"我说的是 X"）
        4. cross_rules_hook     — 交叉意图规则
        5. followup_hook        — 显式追问关键词
        6. （未来扩）cache lookup + LLM 分类 — Phase 2 下沉到 base

        每个 stage 的 fallback 顺序：
        a) hook 提供 → 调 hook
        b) hook=None 但 config 对应关键词字段非空 → 用默认实现（关键词命中即匹配）
        c) 都没 → 跳到下一 stage

        默认实现（仅在 hook=None 时启用 — Codex review P2 fix，2026-05-20）：
        - security_deny_kw: 任一 kw 在 query 中 → security_denial / 1.0
        - negative_kw: 任一 kw 在 query 中 → negative_feedback / 1.0
        - cross_intent_rules: 各组 keywords_all 各至少命中 1 个 → target_intent / 0.95
        - followup_kw: kw 命中 + state.last_intent 非空 → last_intent / 0.85
        - correction 无默认（业务相关，必须 L3 自己 hook）

        Phase 1：所有 hook + 默认都返 None → 返 _continue=True 让 L3 接管
        cache + LLM 分类。
        """
        cfg = self.config

        # Stage 1: security_deny
        r = await self._run_security_deny(query)
        if r is not None:
            return self._validate_intent(r, "security_deny")

        # Stage 2: negative_feedback
        r = await self._run_negative(query)
        if r is not None:
            return self._validate_intent(r, "negative_feedback")

        # Stage 3: correction（只有 hook 路径，无默认实现）
        if cfg.correction_hook is not None:
            r = await cfg.correction_hook(query, state)
            if r is not None:
                return self._validate_intent(r, "correction_hook")

        # Stage 3.5: sticky_clarify（J6/5-vip）——clarify 多轮复用上一轮 intent。
        # 置于 correction（Stage 3）之后：用户在 clarify 中显式纠正意图时，correction 先生效，
        # 不被 sticky 短路；普通澄清回答则走 sticky 复用。
        r = self._run_sticky_clarify(state)
        if r is not None:
            return self._validate_intent(r, "sticky_clarify")

        # Stage 4: cross_intent_rules
        r = await self._run_cross_rules(query)
        if r is not None:
            return self._validate_intent(r, "cross_intent_rules")

        # Stage 5: followup_keyword
        r = await self._run_followup(query, state)
        if r is not None:
            return self._validate_intent(r, "followup_keyword")

        # 所有 stage 都返 None → L3 继续走 cache + LLM（base 不介入）
        return {"intent": "", "confidence": 0.0, "_continue": True}

    def _run_sticky_clarify(self, state: BaseState) -> RouterResult | None:
        """J6/5-vip：clarify 多轮——澄清挂起且有上一轮 intent 时直接复用，不再分类。"""
        if state.get("clarify_pending") and state.get("last_intent"):
            return {"intent": state["last_intent"], "confidence": 0.85}
        return None

    async def _run_security_deny(self, query: str) -> RouterResult | None:
        cfg = self.config
        if cfg.security_deny_hook is not None:
            return await cfg.security_deny_hook(query)
        if cfg.security_deny_kw and any(kw in query for kw in cfg.security_deny_kw):
            return {"intent": "security_denial", "confidence": 1.0}
        return None

    async def _run_negative(self, query: str) -> RouterResult | None:
        cfg = self.config
        if cfg.negative_hook is not None:
            return await cfg.negative_hook(query)
        if cfg.negative_kw and any(kw in query for kw in cfg.negative_kw):
            return {"intent": "negative_feedback", "confidence": 1.0}
        return None

    async def _run_cross_rules(self, query: str) -> RouterResult | None:
        cfg = self.config
        if cfg.cross_rules_hook is not None:
            return await cfg.cross_rules_hook(query)
        for rule in cfg.cross_intent_rules:
            # 各组 keywords_all 各至少命中 1 个 → 触发 target
            if all(
                any(kw in query for kw in group)
                for group in rule.keywords_all
            ):
                # target 必须 ∈ taxonomy（防 bot8p 配了 moii 意图等）
                if rule.target_intent in cfg.intent_taxonomy:
                    return {"intent": rule.target_intent, "confidence": 0.95}
        return None

    async def _run_followup(self, query: str, state: BaseState) -> RouterResult | None:
        cfg = self.config
        if cfg.followup_hook is not None:
            return await cfg.followup_hook(query, state)
        last_intent = state.get("last_intent", "")
        if cfg.followup_kw and last_intent and any(kw in query for kw in cfg.followup_kw):
            return {"intent": last_intent, "confidence": 0.85}
        return None

    async def route_node(self, state: BaseState) -> RouterResult:
        """[F3 / D11] LangGraph 节点适配器 — 单参数 (state) 签名，给 build_graph 用。

        build_graph(router_fn=...) 期望节点签名 `(state) -> dict`，但 `route()`
        本身是 `(query, state)` 双参数。本方法：
        1. 从 state.messages 提取 query
        2. 调 route() 跑 hook 链
        3. 如 hook 命中（intent 非空）→ 直接返
        4. 如 _continue=True：
           - config.cache_llm_fallback 提供 → 调它拿 cache + LLM 结果
           - 否则 → 用 default_intent + confidence_threshold 兜底，让 dispatcher 走 fallback skill

        **让 RouterBase 实例可以直接传给 build_graph**（含 _continue 兜底，
        不会让 dispatcher 拿到空 intent 破图 — Codex review P2-5 修 2026-05-20）：

            router = RouterBase(config)
            build_graph(router_fn=router.route_node, intake_fn=...).compile()
        """
        from core.state import get_last_user_message
        from core.cost_tracker import set_intent
        query = get_last_user_message(state)
        result = await self.route(query, state)
        if not result.get("_continue"):
            # [P2 #1] cost_tracker 归因 — 跟 engine.nodes.router.router_node 行为一致
            set_intent(result.get("intent", ""))
            return result
        # _continue=True：所有 hook 都 None
        cfg = self.config
        if cfg.cache_llm_fallback is not None:
            fallback_result = await cfg.cache_llm_fallback(query, state)
            # P1 #2: cache_llm_fallback 返 intent 也要校验 taxonomy
            validated = self._validate_intent(fallback_result, "cache_llm_fallback")
            set_intent(validated.get("intent", ""))
            return validated
        # 没 fallback → 兜底返 default_intent（不让 dispatcher 拿到空 intent）
        set_intent(cfg.default_intent)
        return {
            "intent": cfg.default_intent,
            "confidence": cfg.confidence_threshold,
        }
