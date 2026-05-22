"""[F3] intake 节点抽象基类 — 跨 app 共享层。

5-vip 根因 4："bot8p 跑了店长不需要的画像链路"（intake.py:154 触发
user.init + memory.get，店长根本没卡号）。修复路径（架构 v1.1 D1 / D10）：
- L1 base（本文件）：定义身份信任链 + facts_loader hook 契约
- L3 注入（apps/bot8p/nodes/intake.py、apps/moii/nodes/intake.py 可选）：
  实例化 IntakeBase + 传入 app-specific 的 IntakeConfig

架构 v1.1 D10：FactsLoader hook 收紧为 Protocol：
- 返回类型 Mapping[str, JsonScalar] 而非 dict（防 L1 节点遍历 mutate）
- L1 不消费返回值的具体 key，只整体注入到 `state[f"{app}_facts"]`
- L3 自己写消费者（dispatcher / router prompt builder 用 facts dict）

Phase 1（本 PR）：仅定义 base + IntakeConfig 字段契约；不强制 moii 立即迁移。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping

# 类型别名
JsonScalar = str | int | float | bool | None
BaseState = dict[str, Any]

# D10: FactsLoader Protocol — L1 只整体 inject 不遍历
FactsLoader = Callable[[BaseState], Awaitable[Mapping[str, JsonScalar]]]


@dataclass
class IntakeConfig:
    """L3 应用通过 `IntakeBase(config)` 注入的配置。

    Phase 1 字段集：

    必填：
    - app: "moii" | "bot8p" — namespace 隔离 + facts 注入 key 前缀

    可选：
    - auth_level_resolver: (state) → str — 解析当前请求的认证级别
      （moii: paper_id 等顾客 token; bot8p: operator_id + bcrypt token）
      返回如 "guest" / "user" / "operator" / "admin"
    - facts_loader: FactsLoader — D10，返 Mapping[str, JsonScalar]
      moii 用：拉 user_memory 画像
      bot8p 用：M1 暂返 {}，M3 才接 shop_facts
    """
    app: str
    auth_level_resolver: Callable[[BaseState], str] | None = None
    facts_loader: FactsLoader | None = None


class IntakeBase:
    """跨 app 共享的 intake 节点骨架（架构 v1.1 D1 / D10）。

    使用：
        config = IntakeConfig(
            app="bot8p",
            auth_level_resolver=resolve_operator_auth,
            facts_loader=bot8p_facts_loader,  # M1: return {}
        )
        bot8p_intake = IntakeBase(config)

    Phase 1 边界：base 只跑通用步骤：
    1. install request_id / tracing (Phase 2 — 暂不动)
    2. auth_level = config.auth_level_resolver(state)  → state["auth_level"]
    3. session_store.load_persist_fields(state, app)   (Phase 2 — 暂不动)
    4. if facts_loader: facts = await loader(state)
       → state[f"{app}_facts"] = facts  (namespaced key 防覆盖)

    Phase 2 才把现 engine/nodes/intake.py 的具体业务（user.init / memory.get
    / 反向训练 hook 等）下沉到 base / 拆到 L3。
    """

    def __init__(self, config: IntakeConfig) -> None:
        if config.app not in ("moii", "bot8p"):
            raise ValueError(
                f"IntakeConfig.app 必须是 'moii' 或 'bot8p'，得到 {config.app!r}"
            )
        self.config = config

    async def intake(self, state: BaseState) -> dict[str, Any]:
        """主入口：跑通用 intake 步骤，返**partial updates** dict（不返完整 state）。

        ⚠️ **必须返 partial dict**：LangGraph 用 reducer 把节点返回的 dict
        merge 进 state。如果返 `{**state, **updates}`，state 里的 reducer-backed
        字段（如 `tool_results` 用 `operator.add`）会被**重复 merge** — 例如
        intake 前已有 5 条 tool_results，返完整 state 会再 add 一次 → 10 条。
        （Codex review P2，2026-05-20）

        Phase 1 仅实现 auth_level + facts_loader 两步；其余（request_id /
        session_store / 反向训练）保留在 L3 节点函数里。
        """
        cfg = self.config
        updates: dict[str, Any] = {}

        # Step 2: auth_level resolve
        if cfg.auth_level_resolver is not None:
            try:
                updates["auth_level"] = cfg.auth_level_resolver(state)
            except Exception as e:
                # 不阻塞主流程；记错不抛
                import logging
                logging.getLogger(__name__).warning(
                    "auth_level_resolver failed: %s", e, exc_info=True,
                )

        # Step 4: facts_loader（D10：整体 inject 到 namespaced key，L1 不遍历）
        if cfg.facts_loader is not None:
            try:
                facts = await cfg.facts_loader(state)
                if facts is None:
                    facts = {}
                # D10: 用 Mapping 而非 dict，L1 不 mutate
                updates[f"{cfg.app}_facts"] = dict(facts)
            except Exception as e:
                import logging
                logging.getLogger(__name__).warning(
                    "facts_loader failed: %s", e, exc_info=True,
                )

        # Step 5: [Q2 / MOII-321] 维护 recent_queries 滚动队列（behavior trigger 数据源）
        # 每轮 append 最新 user query，保留最近 RECENT_QUERIES_MAX 条
        from core.state import get_last_user_message
        last_q = get_last_user_message(state).strip()
        if last_q:
            recent: list[str] = list(state.get("recent_queries") or [])
            recent.append(last_q)
            updates["recent_queries"] = recent[-_RECENT_QUERIES_MAX:]

        # 只返 partial updates（让 LangGraph 自己 merge 进 state，避免重复 reducer）
        return updates


# care_rules behavior trigger 用 — 保留最近 N 条 user query 做 pattern 匹配
_RECENT_QUERIES_MAX = 5
