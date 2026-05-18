# ADR-0001: AgentState 拆类（BaseState / MoiiState / Bot8pState）

| 项 | 值 |
|---|---|
| 状态 | Accepted |
| 决策日期 | 2026-05-14 |
| 决策人 | 邓晖（@MouXiaoJun，Tech Lead） |
| 知会 | 陈洪印 / 唐超 / 何建峰 / 肖仕华 |
| 关联 task | MOII-415 |
| 关联 PR | （本 PR） |

---

## 1. 背景

### 1.1 当前 `AgentState` 结构

`langgraph-server/core/state.py:41` 定义 `AgentState(TypedDict, total=False)`，83 行，承担 LangGraph engine 跨节点状态总线。当前字段（按用途分组）：

| 用途 | 字段 |
|---|---|
| 消息历史 | `messages: Annotated[list[BaseMessage], add_messages]` |
| 会话标识 | `conversation_id` |
| MOII 专属用户上下文 | `paper_id` / `machine_id` / `user_name` / `site_id` / `session_id` / `user_memory` |
| 通用控制 | `auth_level` / `input_modality` |
| 路由结果 | `intent` / `confidence` / `last_intent` |
| 规划执行 | `plan: list[PlanStep]` / `tool_results: Annotated[list[ToolResult], operator.add]` |
| 多 Agent | `agent_results: list[dict]` |
| 输出 | `response: str` |

全仓引用 `AgentState` 的位置 **10 个文件 / 23 处**（engine/nodes 全套 + apps/moii/dify_compat.py + core/state.py 自身）。

### 1.2 三个问题

**问题 1：MOII 专属字段污染共用底座**
- `paper_id` / `machine_id` / `site_id` 是 8 圈网吧用户的标识，纯 MOII C 端语义
- bot8p B 端是「店长」视角，根本没有 `paper_id`；它需要 `shop_id` / `owner_id`
- 当前所有 engine 节点都从 `state["paper_id"]` 取值，bot8p 复用底座时必须放 placeholder `paper_id="shop:xxx"` —— 这是 hack

**问题 2：PR #73 引入的命名碰撞（即将合 main）**
- PR #73 `apps/moii/services/voice/agent_state.py:29` 定义 `class AgentState(str, Enum)` —— voice 5 态枚举（IDLE / LISTENING / SPEAKING / ...）
- 跟 `core/state.py` 的 `AgentState(TypedDict)` **同名**
- #73 合 main 后 codebase 出现两个完全不同的 class 占同一个名字，import 路径区分但 grep / IDE 跳转混乱

**问题 3：bot8p L4-A `shop_facts` 三表上线无落地点**
- 方案文档 `bot8p_平台化方案_v1.0_2026-05-12.md` §4.4 设计的 `shop_facts` / `shop_episodes` / `shop_kpi_daily` 三表带 `shop_id` discriminator
- 当前 `AgentState` 无 `shop_id` 字段，三表查询接到 engine 时无地方放当前 `shop_id`

### 1.3 触发时机

- 5/14 阻塞拍板 — 否则唐超 #106/#107 (bot8p Phase 3.1/3.2) 合 main + 邓晖 #73 (LiveKit voice) 合 main 后被动适配，返工面更大
- 双 demo 月底稳定运行（[MOII-429](https://rd.sdtads.com)）要求 MOII / bot8p 共底座但语义清晰

---

## 2. 决策

**采用方案 B：拆类继承 — `BaseState` + `MoiiState(BaseState)` + `Bot8pState(BaseState)`。**

```python
# core/state.py
class BaseState(TypedDict, total=False):
    """所有 app 共用的通用 LangGraph state。"""
    messages: Annotated[list[BaseMessage], add_messages]
    conversation_id: str
    app_id: str                          # "moii" | "bot8p" — 节点分流用
    auth_level: str                      # identified / machine_only / anonymous
    input_modality: str                  # text | voice
    intent: str
    confidence: float
    last_intent: str
    plan: list[PlanStep]
    tool_results: Annotated[list[ToolResult], operator.add]
    agent_results: list[dict]
    response: str


class MoiiState(BaseState, total=False):
    """MOII C 端（网吧用户视角）专属字段。"""
    paper_id: str                        # 8圈会员 ID
    machine_id: str                      # 客户机 ID（如 PC017）
    user_name: str
    site_id: str                         # 门店 ID
    session_id: int                      # 画像服务会话 ID
    user_memory: str                     # 自然语言画像摘要


class Bot8pState(BaseState, total=False):
    """bot8p B 端（店长视角）专属字段。"""
    shop_id: str                         # 店铺 ID（多店隔离 discriminator）
    owner_id: str                        # 店主 paper_id（用 8圈系统老板账号）
    shop_facts: dict                     # 缓存的 shop_facts 画像（类比 MOII user_memory）
```

### 2.1 voice/agent_state.py 改名

PR #73 引入的 `apps/moii/services/voice/agent_state.py` 中的 `AgentState(Enum)` **改名 `VoiceState`**，避免命名碰撞。

### 2.2 `AgentState` 别名保留（一次性）

为最小化 PR diff，保留 `AgentState = MoiiState` 作为兼容别名（标 deprecated），让现有 engine 节点 import 不动。**后续 PR 逐步替换为显式 `MoiiState` / `Bot8pState` / `BaseState`**。

---

## 3. 备选方案

### 方案 A — 改名 + 加 `app_id` discriminator（最小改动）

只改 `voice/agent_state.py` 的 `AgentState` 为 `VoiceState` 解碰撞，给 `core/state.py` `AgentState` 加 `app_id` 字段做运行时区分。

**优点**：diff 最小，PR 合并风险最低
**缺点**：
- `paper_id` / `shop_id` 仍混在同一类，bot8p 复用底座时仍是 hack
- 写代码时 `state["paper_id"]` 在 bot8p 节点里语义错位
- 失去类型检查（写错字段 mypy 看不出来）

**拒绝**：解决了命名碰撞，但没解决根本问题（MOII / bot8p 字段污染）。

### 方案 C — 全字段平铺加 `app_id`（最重）

所有 MOII / bot8p 字段都进同一 TypedDict，用 `app_id` 区分。

```python
class AgentState(TypedDict, total=False):
    app_id: str                # "moii" | "bot8p"
    # MOII fields
    paper_id: str
    machine_id: str
    # bot8p fields
    shop_id: str
    owner_id: str
    ...
```

**优点**：保持单一 state 类，节点不用区分
**缺点**：
- 字段空间 30 → 80+，看一眼就头大
- bot8p 多店进来后 `shop_facts` 跟 MOII `user_memory` 混在一处
- 失去语义隔离，新人难懂
- 跟 LangGraph 推荐的"state per graph"实践相违

**拒绝**：用单一类硬扛多 app 是反模式。

---

## 4. 影响范围

### 4.1 文件改动清单

| 类型 | 文件 | 改动 |
|---|---|---|
| 核心 | `core/state.py` | 拆 3 类 + 别名 `AgentState=MoiiState` |
| Apps | `apps/moii/main.py` | 显式用 `MoiiState`（向后兼容期可继续用 `AgentState` 别名） |
| Apps | `apps/bot8p/main.py` | 显式用 `Bot8pState` |
| Voice | `apps/moii/services/voice/agent_state.py`（#73 引入，pending） | `AgentState(Enum)` → `VoiceState(Enum)` |
| Engine 共用 | `engine/nodes/intake.py` / `router.py` / `dispatcher.py` / `planner.py` / `executor.py` / `aggregator.py` / `responder.py` / `graph.py` | 函数签名从 `AgentState` 改为 `BaseState`（共用部分）；MOII 专属逻辑保留 `MoiiState` |
| Compat | `apps/moii/dify_compat.py` | 保持 `AgentState` 别名 → 自动指 `MoiiState` |

### 4.2 跟其他 open PR 的关系

| PR | 影响 | 处理 |
|---|---|---|
| #73 LiveKit Agent | 引入 `voice/agent_state.py:AgentState(Enum)` 命名碰撞 | **#73 rebase 此分支 + 改名 `VoiceState`** |
| #106/#107 bot8p Phase 3.1/3.2 | 引入 `apps/bot8p/`，主类用 `AgentState` | **#106 rebase 后切 `Bot8pState`**（兼容期可保留 `AgentState` 别名先合，followup 显式替换） |
| #91 食物护栏 / #89 docs / #96 T1 / #98 T2 / #79 / #80 / #103 | 不动 AgentState 类定义，只用现有字段 | **不受影响**，可独立合 main |

### 4.3 后续待 followup

- 6 月初做 follow-on PR 把所有 `engine/nodes/*.py` 显式切到 `BaseState`（共用节点）/ `MoiiState`（MOII 专属逻辑），删 `AgentState` 别名
- bot8p `Bot8pState` 的 `shop_facts` 字段配合 [bot8p L4-A shop_facts 三表](../../方案文档/bot8p_平台化方案_v1.0_2026-05-12.md#44-l4-a-单店养成) 启用，由唐超 [MOII-451](https://rd.sdtads.com)（5/25-5/26 三表 schema）跟进

---

## 5. 迁移步骤

1. 本 PR 在 `core/state.py` 引入 `BaseState` / `MoiiState` / `Bot8pState`，保留 `AgentState = MoiiState` 别名
2. `apps/moii/main.py` import 切到显式 `MoiiState`（验证类型 narrow 正确）
3. `apps/bot8p/main.py` 切到 `Bot8pState`（39 行 stub 改造极小）
4. `engine/nodes/*.py` 函数签名 **本 PR 不改**（用别名继续 `AgentState`），followup PR 再切
5. PR #73 rebase 主分支 + `VoiceState` 改名（PR #73 owner 邓晖自己做，task #419 同步）
6. PR #106/#107 rebase 主分支 + Bot8pState 切换（task #443/#444 同步，唐超做）
7. 单测全过 + docker-compose up 验证

---

## 6. 回滚预案

- 本 PR 若合 main 后出现严重 regression：`git revert <merge-commit-sha>` 一次性退回
- `AgentState = MoiiState` 别名保证 revert 后老代码 import 不破
- 数据库 schema 不变（纯 Python 类型重构）—— 零 DB 风险

---

## 7. 验收标准

- [ ] `pytest langgraph-server/` 全过
- [ ] `docker-compose up langgraph-moii` 启动不报错
- [ ] `docker-compose up langgraph-bot8p` 启动不报错（即使 bot8p 仅 39 行 stub）
- [ ] `mypy langgraph-server/core/state.py` 类型检查通过
- [ ] 本 ADR 文档落 `docs/architecture/decisions/0001-agentstate-split.md`
- [ ] PR #73 owner 收到知会，准备 rebase + `VoiceState` 改名
- [ ] PR #106/#107 owner 收到知会，准备 rebase + `Bot8pState` 切换

---

## 8. 版本

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-05-14 | v1.0 | 初版 — 决策 B 拆类，关联 task MOII-415 |
