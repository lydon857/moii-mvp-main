"""[Q2 / MOII-321] CareRulesEngine — 多触发规则引擎。

从 #126 极简版（硬编码余额单触发）演进到多触发引擎，支持 4 类触发分类 +
冷却防骚扰 + 优先级排序。

## 4 类触发分类

| trigger_type | 含义 | trigger_config 字段 | 例 |
|---|---|---|---|
| `time_window` | 时段触发 | `start_hour`, `end_hour` | 11:00-13:00 / 17:30-19:30 饭点推送 |
| `state` | 状态触发 | `field`, `op`, `value` | balance < 10 → 余额提醒 |
| `behavior` | 行为触发 | `query_pattern` | 用户连续 2 次提"游戏" → 推荐 |
| `accumulator` | 累计触发 | `field`, `threshold`, `window_sec` | 4h 上机 → 提醒休息 |

## 与 Q1 ActionDef 关系

Q1 提供了 `ActionDef(name, trigger, execute)` + `register_action()` 框架；本模块
不改 ActionDef，而是建立：

1. `CareRule` dataclass — 用 4 类 trigger_type 描述规则
2. `CareRulesEngine` — 加载 YAML + 维护 cooldown 状态 + 按优先级匹配
3. `engine.to_action_def(rule)` — 把 CareRule 转成 ActionDef 注册到 action_flow

## 设计原则（Karpathy 4）

- **不重复 Q1 ActionDef**：CareRule 是 rule 配置层，ActionDef 是 graph 节点契约层
- **不实现具体 5 个动作**：Q3/Q4/Q5 单独 task 填实际 execute 逻辑；本模块只做引擎
- **DSL 由 caller load**：CareRulesEngine 不绑死 YAML 路径，caller (lifespan) 决定
  从哪儿加载（多店 site_id 各自一份 YAML）
- **cooldown 在引擎内**：Q1 ActionDef 没有 cooldown 字段，本模块用单独的 dict 维护
  `rule_name → next_trigger_ts`，跟 ActionDef 解耦

## 跨 app 隔离

CareRulesEngine 实例化时锁定 app（"moii" / "bot8p"），trigger 函数内部不再检查 app —
由 lifespan 决定一个 app 加载一个 engine + 注册它的 rules。

参考: docs/architecture/moii/L4_Agent动作流架构稿_v0.1_2026-05-13.md
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Literal

logger = logging.getLogger(__name__)

# trigger_type 枚举（runtime 校验用）
TRIGGER_TYPES = frozenset({"time_window", "state", "behavior", "accumulator"})

# state.op 操作符（state-trigger 用）
_STATE_OPS = frozenset({"eq", "neq", "lt", "lte", "gt", "gte", "in", "not_in"})


@dataclass(frozen=True)
class CareRule:
    """care rule 配置 — lifespan 加载期 immutable。

    Args:
        name: rule 唯一名（如 "balance_low_push"），同时也是 ActionDef.name
        trigger_type: 4 类之一（time_window / state / behavior / accumulator）
        trigger_config: 该 type 专用配置，schema 见 4 类 trigger 求值函数 docstring
        priority: 1-10 越大越优先（多 rule 同时命中按此排序）
        cooldown_sec: 同 rule 上次触发后 N 秒内不再触发（防骚扰）
            **cooldown 维度**: (rule_name, app, scope_id) — 不同用户/门店互不影响
            （陈洪印 review #152 P1#1，2026-05-21）
        message: 推送给用户的文本。**Phase 1 仅按原样写入 state.action_flow_message**，
            不支持模板渲染 / 占位符（Phase 2 aggregator 消费时若需要占位再加）
        intent_override: 触发时改写 router intent（None = 不改写）
    """
    name: str
    trigger_type: Literal["time_window", "state", "behavior", "accumulator"]
    trigger_config: dict[str, Any]
    priority: int = 5
    cooldown_sec: int = 3600
    message: str = ""
    intent_override: str | None = None

    def __post_init__(self) -> None:
        if self.trigger_type not in TRIGGER_TYPES:
            raise ValueError(
                f"CareRule {self.name!r}: trigger_type={self.trigger_type!r} 非法，"
                f"必须是 {sorted(TRIGGER_TYPES)}"
            )
        if not 1 <= self.priority <= 10:
            raise ValueError(
                f"CareRule {self.name!r}: priority={self.priority} 越界 [1, 10]"
            )
        if self.cooldown_sec < 0:
            raise ValueError(
                f"CareRule {self.name!r}: cooldown_sec={self.cooldown_sec} 必须 >= 0"
            )


# ── 4 类 trigger 求值函数 ──────────────────────────────────


def _eval_time_window(state: dict, config: dict, now: float) -> bool:
    """时段触发：当前小时数在 [start_hour, end_hour) 内（24h 制）

    config:
        start_hour: int 0-23
        end_hour: int 1-24（含 24 用于覆盖到次日 0 点边界）
    """
    start = config.get("start_hour")
    end = config.get("end_hour")
    if start is None or end is None:
        return False
    # 用 state["__time_override"] 注入测试时间，否则用 now
    ts = state.get("__time_override", now)
    current_hour = time.localtime(ts).tm_hour
    if start <= end:
        return start <= current_hour < end
    # 跨午夜的情况（如 22:00-02:00）：当前在 [start, 24) ∪ [0, end)
    return current_hour >= start or current_hour < end


def _resolve_state_field(state: dict, dotted_path: str) -> Any:
    """按 dotted path 取 state 字段（"user_memory.balance"）"""
    parts = dotted_path.split(".")
    cur: Any = state
    for p in parts:
        if isinstance(cur, dict):
            cur = cur.get(p)
        else:
            return None
        if cur is None:
            return None
    return cur


def _eval_state(state: dict, config: dict, now: float) -> bool:
    """状态触发：state[field] op value

    config:
        field: str — dotted path 如 "user_memory.balance"
        op: str — eq / neq / lt / lte / gt / gte / in / not_in
        value: Any — 比较目标
    """
    field_path = config.get("field")
    op = config.get("op")
    value = config.get("value")
    if not field_path or op not in _STATE_OPS:
        return False
    actual = _resolve_state_field(state, field_path)
    if actual is None:
        return False
    try:
        if op == "eq":
            return actual == value
        if op == "neq":
            return actual != value
        if op == "lt":
            return actual < value
        if op == "lte":
            return actual <= value
        if op == "gt":
            return actual > value
        if op == "gte":
            return actual >= value
        if op == "in":
            return actual in value
        if op == "not_in":
            return actual not in value
    except TypeError:
        # 类型不兼容（比如 str < int）→ 不触发，don't raise（rule 错误不能阻塞主流程）
        logger.warning(
            "care_rules state trigger 类型不兼容: field=%s op=%s actual=%r value=%r",
            field_path, op, actual, value,
        )
        return False
    return False


def _eval_behavior(state: dict, config: dict, now: float) -> bool:
    """行为触发：最近一条 user query 含某 pattern 字符串

    config:
        query_pattern: str — 子串匹配（不是 regex，避免 ReDoS）
        match_count_min: int = 1 — 累计命中 N 次才触发（默认 1）

    state 中读取 `recent_queries: list[str]`（最近 N 条 user query，由 intake/router 填充）。
    """
    pattern = config.get("query_pattern", "")
    if not pattern:
        return False
    min_count = config.get("match_count_min", 1)
    recent: list[str] = state.get("recent_queries", []) or []
    hits = sum(1 for q in recent if isinstance(q, str) and pattern in q)
    return hits >= min_count


def _eval_accumulator(state: dict, config: dict, now: float) -> bool:
    """累计触发：state[field] 在窗口期内累计达到阈值

    config:
        field: str — dotted path，值必须是 list[float ts] 或 list[dict{"ts": float, ...}]
        threshold: int = 1 — 触发阈值
        window_sec: int = 3600 — 时间窗口（now - window_sec 内的条目计数）
    """
    field_path = config.get("field", "")
    threshold = config.get("threshold", 1)
    window = config.get("window_sec", 3600)
    items = _resolve_state_field(state, field_path)
    if not isinstance(items, list):
        return False
    cutoff = now - window
    count = 0
    for item in items:
        ts = item if isinstance(item, (int, float)) else (item.get("ts") if isinstance(item, dict) else None)
        if isinstance(ts, (int, float)) and ts >= cutoff:
            count += 1
    return count >= threshold


_EVALUATORS = {
    "time_window": _eval_time_window,
    "state": _eval_state,
    "behavior": _eval_behavior,
    "accumulator": _eval_accumulator,
}


# ── CareRulesEngine ───────────────────────────────────────


@dataclass
class CareRulesEngine:
    """care rules 规则引擎。

    单 app 实例化一次（lifespan 启动期），维护：
    - `rules`: 当前加载的所有 CareRule（按 priority 降序）
    - `_cooldown_until`: (rule_name, app, scope_id) → 下次可触发的 unix ts

    **跨用户/门店隔离**（陈洪印 review #152 P1#1，2026-05-21）：
    cooldown key 含 scope_id (paper_id / shop_id)，A 用户触发某规则后 B 用户
    不会被同名规则压住。scope_id 由 caller 从 state 取（moii 取 paper_id，
    bot8p 取 shop_id；缺省用 ""，等价旧全局行为）。

    **跨 app 隔离**（陈洪印 review #152 P1#3）：
    engine 实例化时绑定 app_name。match() 先检查 state.app_id == self.app_name，
    不匹配直接返 None — 防 moii/bot8p 共进程注册时 ActionDef trigger 串触发。

    用法：
        engine = CareRulesEngine.from_rules([rule1, rule2, ...], app_name="moii")

        rule = engine.match(state)   # 内部按 state.app_id 校验 + scope 隔离 cooldown
        if rule:
            scope = engine.scope_id_from_state(state)
            engine.mark_triggered(rule.name, scope_id=scope)
    """
    rules: list[CareRule] = field(default_factory=list)
    _cooldown_until: dict[tuple[str, str, str], float] = field(default_factory=dict)
    app_name: str = "moii"

    @classmethod
    def from_rules(cls, rules: list[CareRule], app_name: str = "moii") -> "CareRulesEngine":
        """从 CareRule list 构造（按 priority 降序排，方便 match 时短路）"""
        if app_name not in ("moii", "bot8p"):
            raise ValueError(
                f"CareRulesEngine.app_name 必须是 'moii' 或 'bot8p'，得到 {app_name!r}"
            )
        sorted_rules = sorted(rules, key=lambda r: -r.priority)
        return cls(rules=sorted_rules, app_name=app_name)

    def scope_id_from_state(self, state: dict) -> str:
        """从 state 提取 scope_id (cooldown 隔离粒度)：
        - moii: paper_id（顾客 ID）
        - bot8p: shop_id（门店 ID）
        - 缺失 → ""（等价全局行为）
        """
        if self.app_name == "moii":
            return str(state.get("paper_id") or "")
        if self.app_name == "bot8p":
            return str(state.get("shop_id") or "")
        return ""

    def match(self, state: dict, now: float | None = None) -> CareRule | None:
        """匹配第一个未在 cooldown 且 trigger 命中的 rule（按 priority 降序）

        Args:
            state: 当前 graph state
            now: 当前 unix ts（默认 time.time()）— 测试可注入

        Returns:
            最高 priority 命中的 rule，或 None
        """
        # [陈洪印 review #152 P1#3] 跨 app 隔离 — state.app_id 不匹配本 engine 直接 None
        state_app = state.get("app_id")
        if state_app and state_app != self.app_name:
            return None

        if now is None:
            now = time.time()
        scope_id = self.scope_id_from_state(state)
        for rule in self.rules:
            if self._is_in_cooldown(rule.name, scope_id, now):
                continue
            evaluator = _EVALUATORS.get(rule.trigger_type)
            if evaluator is None:
                # 不可能（CareRule.__post_init__ 已校验 trigger_type）
                continue
            try:
                if evaluator(state, rule.trigger_config, now):
                    return rule
            except Exception as exc:
                # rule 求值异常 → 跳过，不阻塞主流程（同 Q1 trigger 异常静默吞）
                logger.warning(
                    "care_rules match 求值异常 rule=%s err=%r",
                    rule.name, exc, exc_info=True,
                )
                continue
        return None

    def mark_triggered(
        self,
        rule_name: str,
        scope_id: str = "",
        now: float | None = None,
    ) -> None:
        """标记 rule 已触发，更新 cooldown 到期时间（按 scope_id 隔离）"""
        if now is None:
            now = time.time()
        rule = next((r for r in self.rules if r.name == rule_name), None)
        if rule is None:
            logger.warning("care_rules mark_triggered: rule=%s 未注册", rule_name)
            return
        key = (rule_name, self.app_name, scope_id)
        self._cooldown_until[key] = now + rule.cooldown_sec
        logger.info(
            "care_rules triggered rule=%s app=%s scope=%s cooldown_until=%.0f (now+%ds)",
            rule_name, self.app_name, scope_id, self._cooldown_until[key], rule.cooldown_sec,
        )

    def _is_in_cooldown(self, rule_name: str, scope_id: str, now: float) -> bool:
        key = (rule_name, self.app_name, scope_id)
        until = self._cooldown_until.get(key)
        if until is None:
            return False
        return now < until

    def clear_cooldowns(self) -> None:
        """清空所有 cooldown — 仅测试 fixture 用"""
        self._cooldown_until.clear()


# ── CareRule → ActionDef 桥接（lifespan 集成接口） ───────────


def to_action_def(rule: CareRule, engine: "CareRulesEngine") -> "Any":
    """把 CareRule 转成 Q1 ActionDef，绑到给定 engine 实例上。

    用法（lifespan 启动期）：

        from engine.action_flow import register_action
        from engine.care_rules import CareRulesEngine, to_action_def
        from engine.care_rules_loader import parse_rules_yaml

        rules = parse_rules_yaml(yaml_text)
        engine = CareRulesEngine.from_rules(rules, app_name="moii")
        for rule in rules:
            register_action(to_action_def(rule, engine))

    返回的 ActionDef:
    - trigger: 调 engine.match() 看是否命中**这一条** rule（按 name 比对）
      - engine.match() 内置 state.app_id 校验，跨 app 直接返 None（陈洪印 P1#3）
    - execute: 命中时 mark cooldown（按 scope_id 隔离）+ 返 partial state update
      - action_flow_message: rule.message 原样写入（field 已在 BaseState schema）
      - 如有 intent_override → 写 state.intent / confidence 改写 router 决策
      - 不写 response / agent_results（遵守 Q1 P2 契约 — Phase 1 不直接产生 agent 输出）
    """
    from engine.action_flow import ActionDef

    async def _trigger(state: dict) -> bool:
        # engine.match() 内部已做 state.app_id 校验 + 按 scope_id 检查 cooldown
        # 本 ActionDef 只关心 rule.name 是否被本次 match 命中（最高优先级胜出语义）
        hit = engine.match(state)
        return hit is not None and hit.name == rule.name

    async def _execute(state: dict) -> dict:
        # 用 engine 算 scope_id（moii=paper_id / bot8p=shop_id / 缺省 ""）
        scope_id = engine.scope_id_from_state(state)
        engine.mark_triggered(rule.name, scope_id=scope_id)
        update: dict[str, Any] = {
            # action_flow_message 已加入 BaseState schema（陈洪印 review #152 P1#2，2026-05-21）
            "action_flow_message": rule.message,
        }
        if rule.intent_override:
            update["intent"] = rule.intent_override
            update["confidence"] = 0.95   # care rules 来源置信度高
        return update

    return ActionDef(name=rule.name, trigger=_trigger, execute=_execute)
