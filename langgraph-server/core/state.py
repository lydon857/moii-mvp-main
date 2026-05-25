"""
MOII v8 — LangGraph State 定义（v8.1 拆类）

拆类背景见 docs/architecture/decisions/0001-agentstate-split.md（ADR-0001，task MOII-415）

  BaseState                ← 所有 app 共用通用状态
    ├── MoiiState           ← MOII C 端（网吧用户视角）
    └── Bot8pState          ← bot8p B 端（店长视角）

`AgentState = MoiiState` 兼容别名已删（F6/MOII-356，v8.1 拆类完成）。
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.graph.message import add_messages


def get_last_user_message(state: dict) -> str:
    """从 state.messages 中提取最后一条用户消息的文本内容。"""
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            return msg.content
    return ""


class PlanStep(TypedDict, total=False):
    """单步计划"""
    step: int
    action: str          # 动作描述
    tool: str            # 工具名 e.g. "billing.balance"
    args: dict           # 工具参数
    depends_on: list[int]  # 依赖的步骤序号（用于条件执行）


class ToolResult(TypedDict, total=False):
    """单个工具执行结果"""
    step: int
    tool: str
    success: bool
    data: dict
    error: str


class BaseState(TypedDict, total=False):
    """
    所有 app 共用的通用 LangGraph state。

    engine/nodes/ 共用节点（router/dispatcher/planner/executor/aggregator/responder）
    的函数签名建议用 BaseState；app 专属节点用 MoiiState / Bot8pState。
    """

    # ── 消息历史（LangGraph 自动管理追加） ──
    messages: Annotated[list[BaseMessage], add_messages]

    # ── 会话标识（落 unresolved_questions 等后置钩子读） ──
    conversation_id: str

    # ── 多 app 隔离标识 ──
    app_id: str               # "moii" | "bot8p" — engine 节点按此分流

    # ── 通用控制（跨 app 同义） ──
    auth_level: str           # identified / machine_only / anonymous
    input_modality: str       # text | voice — 语音时 aggregator 压缩回复 ≤ VOICE_REPLY_MAX_CHARS

    # ── 路由结果（每轮更新） ──
    intent: str               # billing / fault / food / game / faq / multi / unknown
    confidence: float         # 路由置信度 0~1
    last_intent: str          # 上一轮意图，用于追问检测
    # [J1 / 5-vip §B] 上一轮 clarify 提问内容，让本轮"那个"/"对那个"能续接上轮 clarify
    # 跨 app 共用 schema（D6 顺序锁：F6 后 J1 临时只写 MoiiState 端，F9 后切 PERSIST_FIELDS by app）
    last_clarify_query: str
    clarify_pending: bool     # [J6/5-vip] 上一轮是否发了 clarify；本轮 router 据此复用 last_intent (task:MOII-357)

    # ── 规划与执行（每轮更新，兼容旧 planner+executor 模式） ──
    plan: list[PlanStep]
    tool_results: Annotated[list[ToolResult], operator.add]  # 追加模式

    # ── 多 Agent 协同（v8.1 新增） ──
    agent_results: list[dict]  # dispatcher 分派各 Agent 后的结果列表
    # 每个元素: {"intent": str, "sub_query": str, "result": {"answer": str, "tool_calls": list, "success": bool}}

    # ── S1 同问异答（#424/#425） ──
    policy_id: str            # 本轮 dispatcher 选中的 prompt 风格 ID（professional/warm/concise）

    # ── S4 反向训练（#426） ──
    # intake 成功写入的"记住X"facts；dispatcher 据此 short-circuit 确认话术。
    # 必须在此声明：state 是 TypedDict，未声明的 channel 会被 LangGraph 丢弃 →
    # dispatcher 永远读不到 → 确认话术从不触发（用户收到 clarify 兜底）。
    explicit_memory_written: list[dict]

    # ── 最终输出 ──
    response: str             # aggregator/responder 生成的最终回复

    # ── [F3 / D10] IntakeBase 注入的 namespaced facts ──
    # IntakeBase.intake() 用 facts_loader hook 拉的画像数据按 app 注入：
    # - moii_facts: moii 顾客画像（M3 才接，M1 暂为空）
    # - bot8p_facts: bot8p 店长画像（M3 shop_facts，M1 暂为空）
    # 这两个 key 必须在 BaseState schema 里，否则 LangGraph 在 reducer
    # merge 时 drop（Codex review P2-3 2026-05-20）。
    moii_facts: dict[str, Any]
    bot8p_facts: dict[str, Any]

    # ── [Q2 / MOII-321] L4 动作流 care_rules 引擎 ──
    # 必须在 BaseState 否则 LangGraph reducer 时 drop（陈洪印 review #152 P1#2）。
    # - action_flow_message: care rule 触发后 to_action_def 写入的 hint，
    #   Phase 2 aggregator 消费拼到 response；Phase 1 仅写不读（registry 默认空）。
    # - recent_queries: 最近 N 条 user query 滚动队列，behavior trigger 数据源。
    #   生产方：intake_base 节点（每轮 append 最新 query 并保留最近 N=5 条）。
    action_flow_message: str
    recent_queries: list[str]

    # ── [MOII-365 / fix #121] S4 反向训练字段 ──
    # PR #121 review (2026-05-22) 漏的 P1：intake._maybe_reverse_training 写
    # `explicit_memory_written` + `reverse_trained` 给 dispatcher 看，但 BaseState
    # 没声明，LangGraph reducer 可能丢字段 → dispatcher short-circuit 拿不到。
    # - explicit_memory_written: list[dict] — 命中触发词且 facts 全部写入成功时
    #   intake 注入；dispatcher 在「纯记忆指令」时短路出 reverse_training_ack。
    # - reverse_trained: bool — observability，标记本轮是否真的写了 fact（false 时
    #   即便 explicit_memory_written 空也不算反向训练）。
    # - awaiting_memory_fact: bool — P2 #1 触发词命中但 fact 抽不到（如「记住我家
    #   有只猫」regex 触发但抽不出 category/key/value），intake 标记后由 dispatcher
    #   走 clarify 反问而不是 short-circuit ack。
    explicit_memory_written: list[dict[str, Any]]
    reverse_trained: bool
    awaiting_memory_fact: bool


class MoiiState(BaseState, total=False):
    """
    MOII C 端（网吧用户视角）专属 state。

    `paper_id` / `machine_id` / `site_id` 来自 8 圈 SaaS 用户体系；
    `user_memory` 是 memory/profile_generator.py 生成的自然语言画像摘要。
    """

    # ── 用户上下文（跨轮次保持） ──
    paper_id: str             # 8圈会员 ID
    machine_id: str           # 客户机 ID（如 PC017）
    user_name: str            # 用户姓名（来自 queryClientUser）
    site_id: str              # 门店/场所 ID
    session_id: int           # 画像服务的会话 ID（用于行为记录+会话结束学习）
    user_memory: str          # 自然语言画像摘要，从 user.init 加载


class TimeRange(TypedDict, total=False):
    """[D3] last_skill_params 嵌套 TypedDict — 时间范围参数（ISO-8601 字符串存 jsonb）。

    read path 显式 deserialize（架构 v1.1 §2.4）。
    """
    start: str  # ISO-8601 起始（如 "2026-05-19T00:00:00+08:00"）
    end: str    # ISO-8601 结束


class PageAnchor(TypedDict, total=False):
    """[D3] last_skill_params 嵌套 TypedDict — 翻页 anchor（架构 v1.1 §2.4）。"""
    cursor: str
    page: int


class LastSkillParams(TypedDict, total=False):
    """[D3] bot8p 最后一次 skill 调用参数集 — 4 字段锁定（架构 v1.1 §2.4）。

    嵌套 TypedDict 以 ISO-8601 字符串存 jsonb，read path 显式 deserialize。
    """
    time_range: TimeRange | None
    sku: str | None
    operator_id_filter: str | None
    page_anchor: PageAnchor | None


class Bot8pState(BaseState, total=False):
    """
    bot8p B 端（店长视角）专属 state。

    `shop_id` 是 8 圈 SaaS 店铺 ID（多店隔离 discriminator）；
    `shop_facts` 是 memory 系统对 shop_facts 表的画像缓存（类比 MoiiState.user_memory）。

    L4-A v0（[MOII-451] 5/25-5/26）启用三表落库后，shop_facts 由
    `memory/shop_profile_generator.py`（待建）生成。

    [F6 / D3] M1 PR2d/T1 接入需要 8 个新字段（架构 v1.1 §2.4 / PRD §14.1.1）：
    - operator_id / store_id / store_ids: 当前 operator 上下文
    - last_intent / last_query / last_skill_params: 持久化追问语义
    - last_clarify_query / recent_turns: 多轮 clarify 上下文
    """

    shop_id: str              # 店铺 ID（多店隔离 discriminator）
    owner_id: str             # 店主 paper_id（用 8 圈系统老板账号）
    shop_facts: dict          # 缓存的 shop_facts 画像（v0 dict 形态，后续可结构化）

    # ── bot8p 请求入口复用的会话字段（#149 P1.1）──
    # main.py initial_state 写入、engine 共用 aggregator/audit 读取：
    # - site_id: bot8p 审计 store_id 来源（audit.py）+ 响应缓存 key（agents/base.py）
    # - paper_id: 响应缓存 key + aggregator memory 守卫（bot8p 设为 "manager"/user_id）
    # - session_id: aggregator 会话学习守卫（bot8p 暂为 0）
    # 不声明则 state_schema=Bot8pState 后被 LangGraph drop → 审计丢 store_id、缓存 key 串店。
    # （这几个字段与 MoiiState 同名是 M1 复用现状；ADR-0001 后续可上提到 BaseState。）
    site_id: str
    paper_id: str
    session_id: int
    # main.py initial_state 还写入下列 3 字段（mypy P0 / 2026-05-24）：bot8p 侧 machine_id /
    # user_memory 暂为占位空串、user_name 取 req.user_id or "店长"。共用 engine/nodes
    # (dispatcher/intake/planner/responder/aggregator) 用 state.get(...) 读取；不声明则
    # state_schema=Bot8pState 后被 LangGraph drop（同上 #149 P1.1 教训）。
    machine_id: str
    user_name: str
    user_memory: str

    # ── [F6 / D3] 操作员鉴权 + 多轮上下文字段（M1 PR2d/T1 接入用）──
    # intake.bot8p_auth_level 依赖 operator_id + store_id；M1-T1 接 bot8p_operators
    # 表（bcrypt token → operator_id + store_ids）后由请求入口填充，dispatcher 再启用 auth_gate。
    operator_id: str          # 当前请求的 operator（M1-T1 auth_operator 写入）
    store_id: str             # 当前 query 关联的 store（必须 ∈ operator.store_ids）
    store_ids: list[str]      # 当前 operator 可访问的店铺列表
    last_intent: str          # 上一轮路由意图（J1 持久化）
    last_query: str           # 上一轮 user query（J1 持久化）
    last_skill_params: LastSkillParams  # 上一轮 skill 调用参数（D3 锁 4 字段）
    last_clarify_query: str   # 上一轮 clarify 提问内容（J6b sticky_intent）
    recent_turns: list[dict]  # 最近 3 轮对话（J6b sticky_intent 上下文）


# [F6 / D2] AgentState = MoiiState 别名已删（v8.1 拆类完成 task:MOII-356）
# 共用节点 (engine/nodes/*) 全部显式用 MoiiState；新代码用 MoiiState / Bot8pState / BaseState
