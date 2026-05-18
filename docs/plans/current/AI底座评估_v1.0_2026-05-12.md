# MOII AI 底座技术评估报告 v1.3 (v1.0 初版 2026-05-12 起经 4 轮修正)

> **任务**：MOII-237（P0 阻塞）— AI 底座技术评估：LangGraph / Coze / Dify
> **制定日期**：2026-05-12
> **作者**：邓晖（@MouXiaoJun，Tech Lead）
>
> ## 📚 姊妹文档（必读对照）
>
> | 文档 | 位置 | 关系 |
> |---|---|---|
> | **bot8p 平台化方案 v1.0** | `方案文档/bot8p_平台化方案_v1.0_2026-05-12.md` | 战略：L1-L5 演进 + L4-B 联邦学习。本评估的"诉求来源 1" |
> | **bot8p 架构边界分析 v1.2** | `方案文档/bot8p_架构边界分析_v1.0_2026-05-12.md` | 战术：12 隔离项 F1-F12 + 4 层架构。本评估的"诉求来源 2" |
> | **MOII 平台化方案 v1.0** | `方案文档/MOII_平台化方案_v1.0_2026-05-10.md` | C 端 Agent 化方案。本评估的"诉求来源 3" |
> | **健康数据隐私设计** | `docs/architecture/health-data-privacy.md` | PIPL 合规约束。本评估的"诉求来源 4" |
> | `langgraph-server/` | 项目根 | 现状代码事实基线 |
> | `docker-compose.yaml` / `.override.yaml` | 项目根 | 现状部署事实基线 |

---

## 0. 结论先行（TL;DR）— v1.3 修正后

**推荐：继续使用 LangGraph 作为 MOII AI 底座的编排层，不迁出。**

3 句话理由（v1.3 修正事实）：

1. **Coze 双版本均不胜出**：Coze SaaS（火山引擎托管）健康数据控制权不在我方，PIPL Art.28 解释空间风险大；Coze Studio 开源版 11 个月项目 + 20K star，**生态成长快但尚未到生产承接 MOII 规模的临界点**，关键缺多 app 隔离 + 联邦学习架构。
2. **Dify 当前已在使用（RAG 层）**：本项目 v8.0 自 2026-03-30 起是 **"Dify RAG + LangGraph 编排"混合架构**，`dify_compat.py` 是 API facade。**全栈回迁 Dify** 仍要重写 6 个 skill 域 + 8 engine 节点 + 9 memory store，成本 10.5 人月。
3. **LangGraph 满足平台化方案 R1-R7 硬约束**：multi-app 隔离（F1-F12 ongoing）/ AgentState 可拆（F6）/ 联邦学习自定义 state（L4-B）/ 自托管（Ollama + 自建 Postgres）/ 6 周沉淀 **12.6K 业务 LOC + 4K 测试 LOC = 16.6K 总**（**不是 v1.0 误传的 8 个月 / "16K+4K=20K"虚胖**）。

**评分**（6 维度 / 加权 D4 ×2 + D6 ×1.5 / 满分 42.5）：
- LangGraph **36.5**
- Coze Studio **21.5**
- Dify **20**
- Coze SaaS **15**

差距即便扣掉 sunk cost（v1.0 D7 ×2 已删）仍达 **15 分**，主要来自 D1+D2+D3+D6 范式契合度。

**迁移成本（假设迁出 LangGraph）≈ 9-10.5 人月**，详见 §7。

⚠️ **本评估 v1.3 已修复 v1.0 + v1.1 + v1.2 + feiyu9090 review 累计 36 处审查发现**（v1.1: 事实 4 / 逻辑 8 / 论域 4；v1.2: 严重 4 / 中度 6 / 轻度 6；v1.3: feiyu CHANGES_REQUESTED 4），见 §11 版本表。

---

## 1. 现状盘点（基于代码事实，非凭印象）

### 1.1 底座技术栈

| 层 | 组件 | 项目依赖版本 | PyPI latest（2026-05-12 核查）| 文件证据 |
|---|---|---|---|---|
| 编排框架 | LangGraph | `>=0.4.0` | **`v1.2.0`（2026-05-12 当天发布）** | `langgraph-server/requirements.txt` |
| LLM 抽象 | LangChain Core | `>=0.3.0` | `v1.4.0` | 同上 |
| LLM 接入 | LangChain Ollama / OpenAI | `>=0.3.0` | — | 同上 |
| State 持久化 | langgraph-checkpoint-postgres | `>=2.0.0` | `v3.1.0` | 同上 |
| HTTP 框架 | FastAPI | `>=0.115.0` | — | 同上 |
| Schema | Pydantic | `>=2.10.0` | — | 同上 |
| 缓存 / 限流 | Redis (hiredis) | `>=5.0.0` | — | 同上 |
| 语音 | LiveKit Agents | `>=0.11.0,<0.12` | — | 同上 |
| 当前业务版本 | langgraph-server | `v0.3.75` | — | `langgraph-server/VERSION` |

⚠️ **版本风险**：项目依赖 `>=0.4.0`，PyPI 已到 `1.2.0`，跨越 0.4 → 1.x 主版本。理论上 pip 会拉到 1.x，但项目代码可能基于 0.4 ~ 0.6 编写，1.x BC 风险待 §4.4 评估。

### 1.2 引擎结构（`langgraph-server/engine/`，4509 LOC）

```
engine/
├── nodes/
│   ├── intake.py        — 用户初始化 + demographics fact 写入（T1）
│   ├── router.py        — intent 路由 + APP 注入点
│   ├── dispatcher.py    — skill 分派
│   ├── planner.py       — tool 计划
│   ├── executor.py      — tool 调用
│   ├── aggregator.py    — 结果聚合 + food_hallucination_guard 守门
│   └── responder.py     — 回复生成 + 流式
└── (其它：guidance_fsm / food_hallucination_guard / tool_registry)
```

每个 node 是一个 LangGraph `node`，状态流通过 `AgentState` (`core/state.py`)。

### 1.3 Memory 子系统（`langgraph-server/memory/`，1805 LOC）

9 个 store 模块：
- `conversation_store` — 对话存储
- `escalate_store` — 升级人工票
- `memory_keys` + `memory_writer` — Fact 写入（T1 4 demographics keys 已落地）
- `profile_generator` — 用户画像生成
- `room_store` — 房间状态
- `session_store` — 会话状态（PERSIST_FIELDS 按 app 切，F9 待办）
- `unresolved_store` — 未解决问题追踪
- `user_ticket_store` — 用户工单

### 1.4 双 app 现状（`langgraph-server/apps/`）

| App | 位置 | LOC | 状态 |
|---|---|---|---|
| `moii` | `apps/moii/` | 6255 | C 端，生产 |
| `bot8p` | `apps/bot8p/` | ~50（4 文件占位）| B 端，5/20 起搬路由（F7） |

⚠️ **投入时间核实**：v8.0 LangGraph 混合架构首次 commit 是 `5b06527`（**2026-03-30**），到本评估日 2026-05-12 仅 **~6 周**，**不是早期版本误传的"8 个月投入"**。

**LOC 精确口径**（v1.2 修正自洽）：
- 业务代码：apps/moii 6255 + engine 4509 + memory 1805 = **12.6K**
- 测试代码：tests 4090 = **4K**
- 总计：**16.6K**

6 周沉淀 12.6K 业务 + 4K 测试反而证明 LangGraph 团队效率高，但也意味着架构尚年轻，未经长期生产压力检验。

`apps/moii/` 子结构：
- `agents/` — Agent 类
- `skills/` — 6 个 skill 域（`faq` / `billing` / `fault` / `food` / `game` / `_system`）
- `tools/` — 10 个 tool 模块（rag / memory / audio / billing / fault / food / user / http_helper / upstream_auth / __init__）
- `services/voice/livekit_agent.py` — LiveKit Agents 适配（331 LOC）
- `dify_compat.py` — **Dify API 兼容 facade**（关键证据，见 §2.2.3）
- `api_livekit.py` / `api_metrics.py` / `api_room.py` / `api_routing.py` / `api_voice_stream.py` — REST/WS 路由

### 1.5 测试覆盖

- 单测文件：25 个
- 单测代码：4090 LOC

⚠️ **真测试覆盖率（line/branch %）待 `pytest --cov` 跑出**（[§10.1 决策 5](#101-本评估的决策建议v11-调整) followup）。**v1.2 删除"LOC 比 32.4%"数字** — 它既不是覆盖率，也无标杆对比意义，给出反而误导读者。

### 1.6 部署形态（`docker-compose.yaml` + `.override.yaml`）

实际生产跑的服务：
- `langgraph-moii`（端口 8001）+ `langgraph-bot8p`（端口 8200）— 同镜像，APP env 区分
- `livekit`（profile gated，按需起）
- `db_postgres` / `redis` / `weaviate`（RAG 向量库）
- `webapp-conversation` + `qq-adapter`（用户入口）
- `api` / `web` / `worker` / `worker_beat` / `sandbox` / `plugin_daemon`（**Dify RAG 仍在运行的部分**，承担 RAG 编排 + 知识库管理，详见 [§1.7](#17-当前已是分层架构v80-混合架构事实)）

### 1.7 当前已是分层架构（v8.0 混合架构事实）

commit `5b06527` (2026-03-30) 标题原文：**"v8.0 LangGraph 混合架构 — Dify RAG + LangGraph 编排 + 5 Agent"**。

这意味着 **MOII 现在不是单栈 LangGraph，而是已经分层**：
- **编排层**：LangGraph（dispatcher / planner / executor / aggregator / responder / router / intake / FSM 8 节点 + 6 skill）
- **RAG 层**：保留 Dify RAG（webapp-conversation 通过 `dify_compat.py` 走 LangGraph 但 RAG 数据库仍是 Dify 体系）
- **语音层**：LiveKit Agents 0.11.x（内嵌 langgraph-moii 进程，W4 J1 决策）
- **对话前端**：webapp-conversation（沿用 Dify 时代前端，未重写）

**因此 MOII-237 任务"AI 底座技术评估"不应理解为"3 选 1 单一底座"**，而是评估**这个 v8.0 混合架构是否合理 + 是否应该把某层换掉**。本评估的推荐（继续 LangGraph 编排）默认接受其它层各自的分工：
- Dify RAG 是否需要替换为 LightRAG？— 不在本评估范围，单独评估
- LiveKit 是否需要替换为自建 SFU？— 已决（`docs/architecture/voice_proxy_design.md`）
- 前端 webapp-conversation 是否需要重写？— 不影响底座选型

**组合架构的论域**（v1.2 从 §5.3 挪入）：
分层架构是合法论域，但**新加分层一定要新加价值 + 不能新加运维负担**。例如：
- "Coze SaaS 当对话前端 + 自建联邦学习后端" 这种组合 **理论上可行**，但等于在已有 LangGraph + Dify RAG + LiveKit 三层栈上再加 Coze 一层，**变成 4 层栈**，运维复杂度爆增 + 团队 cognitive load 增加；
- 当前 v8.0 三层栈（LangGraph 编排 / Dify RAG / LiveKit 语音）已经是经过权衡的现状，组合架构反驳不构成"迁出 LangGraph"的理由。

### 1.8 agent-shopkeeper 状态

`agent-shopkeeper/DEPRECATED.md`（2026-04-21 标记）：早期独立仓 8P 店长 Agent，已废弃。新位置 = `langgraph-server/apps/bot8p/`。**本评估不展开 agent-shopkeeper，视为历史遗迹**。

---

## 2. 平台化方案对 AI 底座的硬约束

这 7 类硬约束是评估 3 候选方案的标尺。每条来自方案文档段落，不是凭空提的。

### 2.1 R1：多 app 共底座 + 强隔离

**来源**：[架构边界分析 §3 4 层架构](./bot8p_架构边界分析_v1.0_2026-05-12.md#3-推荐架构4-层边界) + [§4 12 隔离项](./bot8p_架构边界分析_v1.0_2026-05-12.md#4-必须做的-12-个具体隔离项)

要求：
- 同镜像同代码库，APP env 切换 → 部署成 `langgraph-moii` / `langgraph-bot8p` / `langgraph-pet`（未来桌宠）
- 每个 app 独立路由 / 独立 intake / 独立 tool 集 / 独立 prompt
- 共用底座：engine 节点骨架 / memory 模块 / config 加载 / cost tracking

### 2.2 R2：AgentState 可拆 per-app

**来源**：[架构边界分析 §9 决策 1（F6 锁定）](./bot8p_架构边界分析_v1.0_2026-05-12.md#9-决策点已于-2026-05-12-由邓晖锁定)

要求：base `AgentState` + per-app extension（`AgentStateMoii` / `AgentStateBot8p`），底座必须允许自定义 TypedDict + 字段扩展。

### 2.3 R3：联邦学习 + 边缘 instinct + 中心蒸馏

**来源**：[bot8p 平台化方案 §3 L4-B PoC](./bot8p_平台化方案_v1.0_2026-05-12.md) + 边界分析 §4.3（F10-F12）

要求：
- 边缘节点（店内 bot8p）可本地训练小模型（instinct 模块）
- 中心服务（bot8p-distill-server，6 月初建仓）聚合 + 蒸馏
- 底座必须开放 LLM 抽象 batch 接口 + 自定义节点（不锁死推理流）

### 2.4 R4：自托管 + PIPL 合规

**来源**：[health-data-privacy.md](../docs/architecture/health-data-privacy.md) + PIPL Art.28/47/48

要求：
- 完全本地化部署（不依赖境外云）
- 健康数据本地存储 + AES-256-GCM 加密
- 日志 / trace 必须 scrub 敏感字段
- 用户 delete / export API 必备

### 2.5 R5：LiveKit / 语音 / 流式

**来源**：`apps/moii/services/voice/livekit_agent.py` + W4 J1 决策（LiveKit worker 内嵌 langgraph-moii）

要求：
- LangGraph 节点可作为 LiveKit Agents worker 运行
- 流式 token-by-token 输出（responder.py 已实现）
- 工具调用结果可中途打断（barge-in）

### 2.6 R6：自定义节点 + 工具注册 + 守门器

**来源**：`engine/nodes/aggregator.py` `food_hallucination_guard` 集成 + `engine/tool_registry.py`

要求：
- 任意位置插入自定义节点（守门 / 审计 / 限流）
- Tool 调用前后 hook（fact 写入 / cost tracking）
- intent_categories 强制（F5）

### 2.7 R7：框架可演进性（v1.2 重新定位：不再用 LOC 阈值倒推）

**来源**：现状盘点 §1（业务 12.6K + 测试 4K = 16.6K 已沉淀，作参考基线非门槛）

要求（任何生产级 AI Agent 框架的通用要求，不是 LangGraph 特有）：
- 框架不能锁死代码组织方式
- 框架升级不能要求重写业务节点
- 框架 breaking change 必须可控（团队能 review + 修复）

⚠️ **v1.1 旧描述"8 个月内沉淀 ≥10K LOC"已删** — 那是从 LangGraph 现状倒推的 confirmation bias 标准。R7 不应是 LOC 门槛，而是"框架能力支持长期演进"。

---

## 3. 评估方法

### 3.1 6 维度（v1.0 → v1.1 调整：删 D7，切换成本独立至 §7）

| # | 维度 | 来源约束 | 备注 |
|---|---|---|---|
| D1 | 多 app 隔离能力 | R1 | 通用维度 |
| D2 | State 管理可控性 | R2 | 通用维度 |
| **D3** | **联邦学习 / 蒸馏支持** | **R3** | ⚠️ **MOII 特异约束**（非通用底座维度），见 §3.3 注解 |
| D4 | 自托管 / 数据合规 | R4 | 通用维度 + **PIPL 一票否决** |
| D5 | 流式 / 语音 / LiveKit 集成 | R5 | 通用维度 |
| D6 | 自定义节点 / 工具 / Hook | R6 | 通用维度 |

**v1.0 → v1.1 关键调整**：
- 原 D7 "团队既有积累 + 切换成本"已删 —— sunk cost 不应作评分维度（经济学 sunk cost fallacy），现挪到 [§7 切换成本](#7-综合矩阵--切换成本估算) 独立讨论，不进加权。
- 此前 v1.0 加权 D7 ×2 给 LangGraph 送 10 分，是立场偏差；v1.1 修正。

### 3.2 评分 + 加权

每维 0-5 分：
- 5 = 原生支持
- 4 = 需轻量配置
- 3 = 需中等改造
- 2 = 需重大改造
- 1 = 几乎无支持
- 0 = 架构性不可能

**加权理由**：
- **D4 ×2**：PIPL 一票否决项。监管硬约束，不是偏好。
- **D6 ×1.5**：**任何生产级 Agent 框架都需要的最低可定制能力**（自定义节点 + 守门器 + tool hook），不是 MOII 特殊偏好。MOII 现状已实证此需求（food_hallucination_guard）。设为偏好权重，不是否决。
- 其它 ×1。

**总分上限** = 5×(1+1+1+2+1+1.5) = **42.5**

### 3.3 D3 联邦学习维度的特异性声明

D3 不是通用底座维度，是 MOII L4-B 特异需求（[bot8p 平台化方案 §3](./bot8p_平台化方案_v1.0_2026-05-12.md)）。把它放进评估矩阵等于把 MOII 路线图当公理。

**保留理由**：L4-B PoC 是邓晖 6 月初确定要做的工作，**目前是 MOII-237 任务背景的硬前提**。

**重审触发**：如果 L4-B PoC 失败 / 放弃（见 §8 触发信号 4），本评估必须重审，因为 Coze / Dify 在 D3 上的 1 分将归零（不再是减分项），矩阵**差距会缩小但不反转**（v1.3 修正：按 [§8.2 信号 4](#82-内因v11-新增) 实际推演，LangGraph 36.5→32.5 / Coze Studio 21.5→20.5，仍领先 12 分）。归零后真正改变的是 D3 不再是核心否决项，可能浮出"分层架构（部分 skill 用 Dify workflow 简化）"的补救方案。

### 3.4 确认偏差自查

7 维度 R1-R7（§2）部分来自 langgraph-server 现有架构能力倒推，存在 **confirmation bias 风险**：

- 如果 MOII 当初选 Coze，今天的"硬约束"大概率列不一样的东西（例如不会有 R1 多 app 隔离，因为 Coze 工作空间是另一种范式）。
- **R3 / R4 不是 LangGraph 决定的**（联邦学习是产品战略 / PIPL 是法律），其它 R1/R2/R5/R6 受现有架构影响。

**应对**：在 [§4.5](#45-对偶审查langgraph-死忠会怎么辩护反对者会怎么挑战) / [§5.4](#54-对偶审查coze-拥护者会怎么辩护) / [§6.5](#65-对偶审查dify-拥护者会怎么辩护) 各加"对偶审查"段，正面回应 LangGraph / Coze / Dify 拥护者会怎么反驳本评估。

---

## 4. LangGraph 评估

### 4.1 概况

- **类型**：Python 库（开源 MIT），LangChain 子项目
- **PyPI latest（2026-05-12 核查）**：`v1.2.0`（**当天发布**，跨过 0.x → 1.x 主版本里程碑）
- **项目依赖版本**：`>=0.4.0`
- **核心模型**：StateGraph + 节点 + 边 + Conditional edges + Checkpointing
- **公司**：LangChain Inc.（Harrison Chase 创立），融资 B 轮 $50M
- **社区**：GitHub **31.9K+ star**（v1.3 修正：v1.2 误用 12K 旧数据，reviewer 2026-05-13 curl GitHub API 核查），Discord 活跃，2026-Q2 1.x 系列稳定化；LangChain 主仓 100K+ star 生态

### 4.2 各维度评分（6 维度，v1.1 调整）

| 维度 | 评分 | 说明 |
|---|---|---|
| D1 多 app 隔离 | **5** | 同镜像 APP env 切已落地（apps/moii vs apps/bot8p）；engine 注入点机制成熟（F3 已 ongoing） |
| D2 State 可拆 | **5** | AgentState 是普通 TypedDict，拆 base + extension 零框架限制（F6 5/19 前合） |
| D3 联邦 / 蒸馏 | **4** | LangChain 抽象层可换任意 LLM；自定义节点跑边缘 instinct 无障碍；batch 接口需补（F12，7-8 月） |
| D4 自托管 / PIPL ×2 | **5 → 10** | 纯 Python 库无云锁定；Ollama + Postgres 本地化已跑通；trace 用 LangSmith 可选（不开就不外发） |
| D5 流式 / LiveKit | **5** | `astream_events` 原生支持 token-by-token；LiveKit Agents 0.11.x 已内嵌（livekit_agent.py 331 行）|
| D6 自定义节点 / hook ×1.5 | **5 → 7.5** | 节点即函数，可插任意位置；food_hallucination_guard 已示例（aggregator.py） |

**加权总分**：5+5+4+10+5+7.5 = **36.5 / 42.5**

### 4.3 风险与缓解

| 风险 | 实情 | 缓解 |
|---|---|---|
| LangGraph 0.6 → 1.x BC | 0.4 → 1.0 (2026 H1) → 1.2 (2026-05-12) 仅 6 个月跨主版本，BC 节奏比预期快 | 锁版本 + 升级 PR 单独 review + 见 §4.4 |
| LangChain 生态膨胀过快 | langchain 1.0 改 import path | 只用 langchain-core + langchain-ollama + langchain-openai，不引 megachain |
| 文档比 SaaS 难学 | 新人上手 2 周 vs Coze/Dify 拖拽 1 天 | 团队已熟（邓晖+陈洪印），新人按 onboarding doc |
| 项目依赖 `>=0.4.0` 漂移到 1.x | pip install 默认拉 latest，可能跑 1.2.0 | **两步走**（v1.3 修正：跟 [§10.1 决策 4 / 4.1](#101-本评估的决策建议v11-调整) 一致）：① 先 pin `>=0.4,<0.5` 防漂移 ② 单独立项升级 1.x（review BC 改动）|

### 4.4 LangGraph 的 3 个致命问题（对称自查，v1.1 新增）

为对称 §5.3 Coze 和 §6.4 Dify 的"3 致命问题"，对 LangGraph 也做同等强度自查：

1. **BC 节奏较快（最致命，v1.2 事实修正）**：
   - **真实节奏**（PyPI 核查 2026-05-12）：
     - `0.4.0` 2025-04-29 → `0.5.0` 2025-06-26 → `0.6.0` 2025-07-28 → `1.0.0` 2025-10-17 → `1.1.0` 2026-03-10 → `1.2.0` 2026-05-12
     - **跨度 13 个月 / 6 个 minor / 主版本 ~6 月一次**
     - 2026 H1 内只有 2 次 release（1.1 + 1.2），**不是 v1.1 报告写的 4 次**
   - 影响：业务代码每次主版本升级要 review 改动；MOII 当前依赖 `>=0.4.0` 实际未 pin，**实际环境很可能跑到 1.x**（pip install 拉 latest），但项目代码基于 0.4-era API 写
   - **风险量化**：1 次主版本升级 ≈ 1-2 工日（按 PR #79 经验），按 6 个月 / 次 = 半年 0.5 工月，相当于团队 sprint 的 1/6
   - **缓解**：见 [§10.1 决策 4 / 决策 4.1](#101-本评估的决策建议v11-调整)，两步走（先 pin 0.4 → 单独立项升级 1.x）

2. **LangChain 生态包名漂移**：
   - 事实：`langchain` 0.x → 1.0 改 import path（megachain 拆解）；`langchain-community` / `langchain-experimental` / `langchain-ollama` / `langchain-openai` 四套包频繁重组
   - 影响：阅读社区代码示例时要注意是哪个版本写的；StackOverflow 答案半年就过期
   - **缓解**：项目代码已经只用 4 个 langchain 包（core / ollama / openai / langgraph），生态膨胀风险有限

3. **架构年轻，6 周沉淀未经长期压力**：
   - 事实：v8.0 LangGraph 混合架构 2026-03-30 才开始（§1.4），相比生产级 Dify (3+ 年生产实践) 或 Coze SaaS (2+ 年商业运营)，**6 周架构未经真实多店/多店主大流量考验**
   - 影响：5/31 demo 之前都属于"验证期"，可能出现没预料到的瓶颈（state 持久化 / checkpoint Postgres 性能 / Redis 锁竞争）
   - **缓解**：5/31 demo 是这个风险的探测器，按 MOII 平台化方案路线图执行

### 4.5 对偶审查：LangGraph 死忠会怎么辩护？反对者会怎么挑战？

**LangGraph 死忠论点**（本评估已采纳）：开源 / 可定制 / Python 原生 / 团队熟。

**反对者可能的挑战 + 本评估的回应**：

| 反对论点 | 强度 | 本评估的回应 |
|---|---|---|
| "LangChain 整个生态是缝合怪" | 中 | 承认。但 MOII 只用 4 个明确包，避开了生态膨胀。见 §4.4 #2 |
| "你们 6 周架构敢撑 100 家店？" | 高 | 不敢，本评估只回答"6 月 demo + L4-A v0"。100 家店规模时（L4-B beta，预计 2026 Q4+）触发 [§8 重审条件](#8-替代场景什么时候应该重新评估)，已在 §8.2 信号 5 内囊括 |
| "为什么不用 langgraph-platform（LangGraph 1.0 起带的 SaaS+自托管）" | 中 | LangGraph Platform 1.x 起有自托管选项（不全是 SaaS 锁定），**但生态尚新（2025-10 起）+ 商业用例公开报告少**，且会引入额外 Platform 服务依赖。本评估优先用 `langgraph` 库本体（已落地），Platform 评估留 §8 信号或单独立项 |
| "Pydantic 2 + FastAPI + LangGraph 这套链路异步 bug 多" | 高 | 承认。PR #79 / #91 / #92 都有异步坑。但 Coze/Dify 也有，框架级问题不可避免 |

---

## 5. Coze 评估

### 5.1 概况（v1.1 事实修正）

- **类型**：字节跳动旗下低代码 Agent 平台
- **两个产品要分开评**：
  - **Coze SaaS**（火山引擎商业）— 闭源 2023+
  - **Coze Studio 开源版**：GitHub `coze-dev/coze-studio` (2026-05-12 核查)
    - 创建：**2025-06-26**（**不是 v1.0 误传的 2025-Q1**）
    - Stars：**20,748**（**不是 v1.0 误传的 < 1K**）
    - Open Issues：**502**（**不是 v1.0 误传的 < 200**）
    - License：Apache 2.0
    - 11 个月项目，2 万 star，生态属于"快速成长期"而非"空白"
- **核心模型**：可视化工作流编辑器 + 内置 LLM（豆包系列 / OpenAI 兼容）
- **优势**：拖拽建 bot 5 分钟上线，国内 NLP 优化
- **劣势**：闭源 SaaS 不可自托管；开源版虽 20K star 但生态成熟度仍不到 MOII 规模要求；架构定制能力弱

### 5.2 各维度评分（v1.1 修正：Coze SaaS / Coze Studio 拆开）

| 维度 | Coze SaaS | Coze Studio | 说明 |
|---|---|---|---|
| D1 多 app 隔离 | 2 | **3** | SaaS "工作空间"=tenant；Studio 开源可自己魔改但非原生设计 |
| D2 State 可拆 | 2 | 2 | 工作流变量是平台托管 JSON，自定义 TypedDict 都不行 |
| D3 联邦 / 蒸馏 | 1 | 1 | 工作流封闭执行环境，边缘 instinct 无接入点（Studio 同理）|
| D4 自托管 / PIPL ×2 | **2 → 4** | **4 → 8** | SaaS 在火山引擎境内但数据控制权不在我们；Studio 可自托管但生态成熟度尚不到 |
| D5 流式 / LiveKit | 3 | 3 | 支持流式 chat；LiveKit 集成都需 bridge |
| D6 自定义节点 / hook ×1.5 | **2 → 3** | **3 → 4.5** | SaaS 沙盒限制 Python 包；Studio 开源可改但要进框架内部 |

**加权总分**：
- Coze SaaS：2+2+1+4+3+3 = **15 / 42.5**
- Coze Studio：3+2+1+8+3+4.5 = **21.5 / 42.5**

### 5.3 致命问题（v1.2 标注分清 SaaS / Studio + 组合架构反驳挪到 §1.7）

1. **PIPL 健康数据合规存疑**（**仅 Coze SaaS**）：火山引擎 Coze 是境内云，但**数据是否完全留在我方控制的 KMS 不透明**。PIPL Art.28 健康数据要求"专门的处理目的+单独同意+严格保护措施"，闭源云接受度低。Coze Studio 自托管不存在此问题。
2. **联邦学习架构不可能**（**SaaS + Studio 都有**）：Coze 设计为中心式工作流编排，**L4-B 中央蒸馏 + 边缘 instinct 完全跑不出来**。如选 Coze，bot8p 平台化方案 L4-B 必须放弃。
   - 组合架构反驳（Coze 前端 + 自建联邦后端）已挪到 [§1.7 组合架构论域](#17-当前已是分层架构v80-混合架构事实)统一讨论。
3. **生态成熟度尚未到生产承接 MOII 规模的临界点**（**仅 Coze Studio**）：
   - 事实：11 个月项目 / 20K star / 502 open issues
   - 横向对比：Dify 4+ 年 / 14 万 star；LangGraph 2+ 年 / **31.9K star**（v1.3 修正） + LangChain 主仓 100K+ star 生态
   - 缺乏：Apache 2.0 但商业级生产案例公开报告 ≈ 0；多 tenant / 多 app 隔离的生产实践未见
   - 押注 Studio = MOII 团队 5 月做 6 月架构选择，但 Studio 的多 app / 联邦学习等关键能力可能要等 Studio 1.0 之后（不公开 roadmap）
   - **6-12 个月内 Studio 可能爆发性成熟**，因此 §8 触发条件加"Studio star > 50K + 1.0 release"重审

### 5.4 对偶审查：Coze 拥护者会怎么辩护？（v1.2 标注 SaaS/Studio）

| Coze 拥护者论点 | 针对版本 | 本评估的回应 |
|---|---|---|
| "Coze 价值在工作流 + 豆包模型一体化打包，分开评对 Coze 不公平" | SaaS | **承认这是 Coze 的核心卖点损失**。本评估按 R1-R7 标尺评，标尺是 MOII 平台化方案需求，工作流+模型一体化恰好不在 R 标尺里（R 标尺只关心隔离/state/合规等）。这不是评估不公平，是评估前提选择决定的 |
| "Studio 11 个月 20K star 已经证明开源生态正在起来" | Studio | 承认增长快，但本评估时间窗（2026-05-12）的事实是 502 open issues 和 0 公开生产案例。§8.1 信号 2 已留 trigger |
| "拖拽建 bot 5 分钟，比 LangGraph 写 Python 快 100 倍" | SaaS + Studio | 5 分钟建 bot ≠ 5 分钟做 MOII 复杂度。MOII 6 skill 域 + 30 字段 state + 联邦学习不是拖拽能搞出来的 |
| "用 Coze SaaS 不用考虑运维，更省人" | SaaS | 接受运维省心，但 PIPL R4 一票否决，省人换不到合规 |
| "Coze SaaS 国内合规其实比想象中好（境内运营 + 数据本地）" | SaaS | 火山引擎确实境内，但**密钥管理在火山 KMS 而非我们**，PIPL Art.28 健康数据"严格保护措施"的解释空间问题待法律评估，不主动押注 |
| "Studio 1.0 release 后能力会齐全" | Studio | 承认，但当前评估是基于 2026-05-12 事实做 5/15 决策，未来能力不能当前事实用。已加 §8.1 信号 2 重审触发 |

---

## 6. Dify 评估

### 6.1 概况（v1.1 事实修正：14 万 star 不是小项目）

- **类型**：开源 LLMOps 平台（langgenius/dify）
- **GitHub 数据（2026-05-12 核查）**：
  - Stars：**141,070**（14 万，全球 Top 5 开源 LLM 项目级）
  - Open Issues：**755**
  - 项目年龄：4+ 年（2023 起）
- **本项目 `docker-compose.yaml` 引用**：`langgenius/dify-api:1.13.2`（已部署，详见 §6.3）
- **核心模型**：可视化 RAG + Workflow + Agent + API 暴露
- **License（v1.3 修正）**：**modified Apache 2.0**（不是纯 Apache 2.0），附加 2 条商业限制（curl GitHub raw LICENSE 核实 2026-05-13）：
  - **(a) Multi-tenant 限制**：未经 Dify 书面授权，不得用 Dify 源码运营 multi-tenant 环境（一个 workspace = 一个 tenant）
  - **(b) LOGO/版权保留**：使用 Dify 前端时不得移除/修改 Dify 控制台和应用中的 LOGO/版权信息
  - 其它一切按 Apache 2.0
- **优势**：开源（虽含商业限制，对 MOII 自用场景影响有限）；自托管成熟；中文文档好；上手快；**生态远超 Coze Studio 和 LangGraph**
- **劣势**：**框架约束强**（state 是平台托管 JSON，自定义节点要写插件）；Workflow vs Agent vs Chatflow 三套范式割裂；自托管要 10+ 容器

### 6.2 各维度评分（v1.1 调整：D4 同分纠正）

| 维度 | 评分 | 说明 |
|---|---|---|
| D1 多 app 隔离 | **3** | "App"是 Dify 一等公民（每个 app 独立 prompt/tool/RAG），但**不能像 LangGraph 那样共享 engine 节点骨架** — 每个 app 重画 workflow |
| D2 State 可拆 | **2** | 变量是平台 JSON；自定义 TypedDict = 不可能；persistence 走 Dify 自己的 conversation/message 表 |
| D3 联邦 / 蒸馏 | **1** | 不可能：Dify 是中心化 LLMOps，边缘 instinct 没有接入点 |
| D4 自托管 / PIPL ×2 | **4 → 8** | 开源自托管成熟（modified Apache 2.0），但 **(i)** 部署事实：docker-compose.yaml 要起 10+ 容器（api/web/worker/worker_beat/sandbox/plugin_daemon/weaviate/ssrf_proxy/db_postgres/redis），LangGraph 1 个容器；**(ii) License 商业限制**（v1.3 评估 reviewer 提出）：multi-tenant 限制对 MOII 实际影响为 0（MOII 是 C 端单实例非 multi-tenant 商业服务）+ LOGO 限制对当前架构（langgraph 编排 + Dify 仅做 RAG，不暴露 Dify console UI 给终端用户）影响为 0。运维 10 容器是 D4 评 4 不是 5 的主因，license 不构成额外扣分 |
| D5 流式 / LiveKit | **3** | 流式支持；LiveKit 集成无原生，需写 adapter |
| D6 自定义节点 / hook ×1.5 | **2 → 3** | 自定义节点 = 写 Python 插件 + 注册到 Dify 插件商店；hook 限于 endpoint webhook |

**加权总分**：3+2+1+8+3+3 = **20 / 42.5**

### 6.3 关键证据：本项目早期是 Dify RAG + LangGraph 编排混合架构（v1.1 叙事精化）

commit `5b06527` (2026-03-30) 标题：**"v8.0 LangGraph 混合架构 — Dify RAG + LangGraph 编排 + 5 Agent"**

精确叙事（**修正 v1.0 的"已迁出"过于绝对化的说法**）：

- **MOII 不是 100% 从 Dify 迁出过**，而是在 v8.0 演进时**做了分层**：编排走 LangGraph，RAG 留 Dify
- `dify_compat.py` 第 1-3 行原文：
  ```python
  """
  MOOI v8 — Dify API 兼容层
  模拟 Dify 的 /v1/chat-messages 接口格式，让 webapp-conversation 无需改动
  """
  ```
- 现在 `docker-compose.yaml` 里的 `api` / `web` / `worker` / `weaviate` 是 **Dify RAG 仍在运行的部分**（不是 v1.0 描述的"残留"）
- 这意味着如果选"全栈 Dify"路径，**需要把 Dify 的 workflow / agent 能力补回来 + 把 LangGraph 6 周积累丢掉**，是双向负担

**论据精度**：Dify 不是被这个项目"彻底淘汰过"，而是在 v8 演进里**被降级到"只负责 RAG 这一层"**。这个降级本身是有意识的架构决策，不是历史包袱。

### 6.4 致命问题（v1.2 标题对称 Coze §5.3）

1. **State 模型不匹配**：MOII 的 `AgentState` 有 ~30 个字段（user_id / app / intent / facts / messages / planning / tool_calls / cost / trace_id ...），全是业务定制。Dify 的变量系统是 KV JSON，强行映射要丢类型 + 丢检查。
2. **多 app 协调复杂度爆炸**：6 个 skill 域 + 8 engine 节点要拆成 6 个 Dify app；原架构里 dispatcher 跨 skill 调度的逻辑，在 Dify 里要变成"app 间 HTTP 调用 + 状态在外部 Redis 协调"。
3. **联邦学习架构不可能**：同 Coze 致命问题 #2（中心式 LLMOps 设计，边缘 instinct 无接入点），L4-B 必须放弃。

### 6.5 对偶审查：Dify 拥护者会怎么辩护？

| Dify 拥护者论点 | 本评估的回应 |
|---|---|
| "Dify 1.13 已经支持 multi-tenant + workflow + agent + chatflow，比 LangGraph 一个 graph 灵活" | 灵活性差异不是问题，**MOII 不需要 4 套范式的灵活，需要 1 套范式深度定制**。Dify 的灵活反而是"哪都能但哪都浅"的劣势 |
| "Dify 14 万 star + 4 年生产实践，比 LangGraph 31.9K star + 6 周混合架构稳" | 生态成熟度对 MOII 没用：本项目用 Dify 时遇到 BC（v1.x → 文档/API 改动）也要适配；LangGraph 1.x 风险类似但代码控制权更大 |
| "Dify plugin ecosystem 比 langchain tool 标准化" | 承认，但 MOII 已经用 langchain tool 写了 10 个 tool 模块，迁移 = 重写 |
| "Dify 自托管 10 容器是当前状态，新版本简化中" | 承认（Dify 1.x 在做 service mesh 精简），但**当前事实**就是 10 容器，未来不确定不能作决策依据 |
| "你们已经在用 Dify RAG 了，扩展成全栈 Dify 比迁出 LangGraph 容易" | **这是最有杀伤力的论点**。回应：扩展全栈 Dify 仍要重写 6 skill 域 + 8 engine 节点 + 9 memory store。即便 Dify RAG 留着，编排层重写不省力 |

---

## 7. 综合矩阵 + 切换成本（v1.1：D7 拆出，迁移成本独立）

### 7.1 评分汇总（6 维度，v1.1 调整）

| 维度 | 权重 | LangGraph | Coze SaaS | Coze Studio | Dify |
|---|---|---|---|---|---|
| D1 多 app 隔离 | ×1 | 5 | 2 | 3 | 3 |
| D2 State 可拆 | ×1 | 5 | 2 | 2 | 2 |
| D3 联邦 / 蒸馏 ⚠️ MOII 特异 | ×1 | 4 | 1 | 1 | 1 |
| D4 自托管 / PIPL ⚠️ 一票否决 | ×2 | **10** | **4** | **8** | **8** |
| D5 流式 / LiveKit | ×1 | 5 | 3 | 3 | 3 |
| D6 自定义节点 / hook | ×1.5 | **7.5** | **3** | **4.5** | **3** |
| **加权总分（/42.5）** | | **36.5** | **15** | **21.5** | **20** |

**v1.0 → v1.1 变化**：
- 原 D7 团队既有积累 ×2 给 LangGraph 送 10 分 / Dify 扣 0 分（sunk cost fallacy）→ **删除**，挪到 §7.2 独立讨论
- 原 D4 LangGraph 5 = Dify 5（同分错）→ **Dify 4 分**（自托管要 10 容器 vs LangGraph 1 容器）
- 原 D6 ×1 → ×1.5（MOII 实际需要的定制能力是关键偏好）
- 原 D4 ×2 不变（PIPL 一票否决）
- Coze 拆 SaaS / Studio 两列

**结论稳定性**：即便删掉 sunk cost 加分，LangGraph **36.5** vs Coze Studio **21.5** 仍有 **15 分差距**，主要来自 D1 + D2 + D3 + D6 的范式契合度，不是积累偏向。

### 7.2 切换成本（吸收 v1.0 D7 维度，v1.2 措辞精化）

**沉没成本不应作评分维度（sunk cost fallacy），但切换工作量是 §7.3 迁移成本估算的客观输入**：

**MOII 已沉淀**（6 周内，v8.0 自 2026-03-30 起）：
- 业务代码 **12.6K LOC**（apps/moii 6255 + engine 4509 + memory 1805）
- 测试代码 **4K LOC**（25 个 test 文件，4090 LOC）
- 总计 **16.6K LOC**
- 团队熟练度：邓晖 + 陈洪印 LangGraph 经验 6 周（不是 6 个月）；唐超处于 review 状态
- 部署事实：langgraph-moii + langgraph-bot8p 双容器 + LiveKit Agents 内嵌 + Postgres checkpoint + Redis 限流 已生产跑过

**切换 = 这些代码归零重写 + 团队重学**。**注意：团队熟练度不作为"留 LangGraph"的论据加分**（v1.1 把 D7 删了），只在估算迁移工量时作为输入用。

### 7.3 迁移成本估算（假设迁出 LangGraph）

**估算基线**：按 LangGraph 现有沉淀线性外推 —
- 业务代码每 1K LOC ≈ 0.4 人月（参考 PR #79 LiveKit 适配 ~330 行实际 ≈ 5 工日 / PR #91 food guard ~150 行实际 ≈ 2 工日）
- 测试每 1K LOC ≈ 0.3 人月
- 跨框架范式翻译 × 1.5 系数（不是 1:1 复刻）
- **按 2 人 senior 算（邓晖 + 陈洪印），不包括唐超**（唐超在 bot8p）
- **不假设"边迁边做"**，按"冻新功能 + 迁 + 再开"线性串联估

⚠️ **人月 vs 日历月（v1.2 关键澄清）**：下表"工量"是**人月**（person-month）。2 人并行 → **日历月 = 人月 / 2**（粗略，忽略沟通损耗）。9 人月 = **4.5 日历月**，10.5 人月 = **5.2 日历月**。§7.4 时间线按日历月折算。

如选 Coze：
| 工作项 | 工量 |
|---|---|
| 6 个 skill 域转 Coze 工作流 | 2.5 人月 |
| 9 个 memory store 改 Coze 持久化 | 1.5 人月 |
| 10 个 tool 模块改 Coze 插件 | 1.5 人月 |
| LiveKit 集成 bridge | 0.5 人月 |
| 4090 LOC 测试体系重建 | 2 人月 |
| 联邦学习架构改 L4-B 备选方案 | **L4-B 直接放弃** |
| 团队学习曲线 | 1 人月 |
| **总计** | **9 人月** |

如选 Dify：
| 工作项 | 工量 |
|---|---|
| 6 skill 域 → 6 Dify app | 2 人月 |
| dispatcher 跨 app 协调 | 1.5 人月 |
| AgentState ~30 字段映射 Dify 变量 | 2 人月 |
| 9 memory store 改 Dify 插件 | 2 人月 |
| 10 tool 改 Dify tool | 1 人月 |
| LiveKit bridge | 0.5 人月 |
| 测试体系重建 | 1.5 人月 |
| 联邦学习 L4-B 放弃 | — |
| **总计** | **10.5 人月** |

### 7.4 收益对比（v1.2 关键修正：日历月折算）

**时间线假设**：迁移工作"冻结新功能 + 迁完 + 再开新功能"线性串联。2 人 senior 并行干。**不假设"边迁边做"**。

| 项 | 留 LangGraph | 迁 Coze Studio（最优 Coze 选项） | 迁 Dify |
|---|---|---|---|
| 5/19 5-vip 修复能合 | ✅ | ❌ 冻结期内不动新功能 | ❌ |
| 5/31 demo 能跑 | ✅ | ❌ 冻结 | ❌ 冻结 |
| L4-A 6/15 demo | ✅ | ❌ 冻结 | ❌ 冻结 |
| **重启新功能时间点**（日历月）| 已在做 | **2026-09 末**（9 人月 ÷ 2 人 ≈ 4.5 日历月）| **2026-10 中**（10.5 ÷ 2 ≈ 5.2 日历月）|
| L4-B PoC | ✅ 6 月初 | ❌ 架构性不可能（D3 = 1）| ❌ 架构性不可能（D3 = 1）|
| PIPL 健康数据合规 | ✅ | ⚠️ Studio 自托管满足，SaaS 依赖火山透明度 | ✅ |
| 团队上手速度 | 6 周熟练 | 老人重学 ~1 月 + 新框架 maturity 风险 | 老人重学 ~1 月 + 框架熟悉但范式不匹配 |
| 5 年后能否承接 100 家网吧（L4-B beta）| ✅（联邦架构成立）| ❌ | ❌ |

**结论**：迁移成本 9-10.5 人月（折合 4.5-5.2 日历月）+ 期间 0 新功能 + L4-B 架构性放弃 + 重启时已错过 L4-A 6/15 demo + 5/31 MOII demo 全部窗口。**不迁移。**

⚠️ **本时间线假设**：
- 2 人 senior 全职并行（不分心其它任务），实际情况下还有 5-vip / T-tasks / review 等占用，**实际日历月会比 4.5/5.2 长**
- 假设"全员迁"，如果"留 LangGraph 同时让唐超学 Coze 备份"是另一个问题，不在本评估范围
- 4.5 日历月看似比 9 个月温和，但仍意味着错过整个 Q2 + Q3 全部里程碑，对 L4-A 6/15 demo 是直接禁止令

---

## 8. 替代场景（什么时候应该重新评估？）

为避免决策固化，列出 **3 外因 + 3 内因 = 6 个触发重评信号**（v1.1 新增内因）：

### 8.1 外因（生态变化）

1. **LangGraph 在 12 个月内连续 3 次重大 breaking change**（不可向后兼容），团队修复成本累计 > 1 人月。当前节奏 0.4 → 1.0 → 1.2 (2026 H1) 已经偏快，**3 次 BC 是放宽到容忍上限**。
2. **Coze Studio 开源版**到 2027 Q1 GitHub star > **50K**（v1.0 误设 30K）+ 1.0 release + 非字节贡献占比 > 30% + 公开生产案例 ≥ 3 家。
3. **国家颁布对 Python LLM 框架的合规白名单**，LangGraph 未入而 Dify 入。当前无此征兆。

### 8.2 内因（v1.1 新增）

4. **L4-B PoC 失败 / 放弃**（6 月底 PoC 报告评审不通过）：
   - 那么 D3 联邦学习维度对所有候选归零（不再是 Coze/Dify 的减分项）
   - LangGraph 加权总分 36.5 → 32.5（4 分来自 D3）
   - Coze Studio 21.5 → 20.5
   - 差距仍在 12 分，结论可能不变，但**应重审**：如果 D3 归零，可能开始评估"分层架构（部分 skill 用 Dify workflow 简化）"
5. **bot8p 团队扩到 > 5 人 / 或 100 家店规模到达（L4-B beta，预计 2026 Q4+）**：
   - F7 独立 bot8p 库 + F10 独立蒸馏仓的成本结构改变
   - 单仓 multi-app 共底座的优势可能变成劣势（多人改同一个 engine 时冲突频繁）
   - 应重审 D1 多 app 隔离需求是否要从"逻辑隔离"升级到"代码仓物理隔离"
   - 应重审 §4.4 #3 架构压力假设（6 周架构 → 100 家店压力下的稳定性）
6. **5/31 MOII demo 翻车（关键能力崩盘）**：
   - 不重审底座（demo 翻车的原因可能是 state 管理 / 工具调用 / RAG 问题，跟底座选型关联弱）
   - 但**应重审 §4.4 致命问题 #3（架构年轻 6 周未压测）**，决定是否延期 L4-A
   - 触发 backup 选项评估：是否需要把某些 skill 拆出来用更成熟的中间件（如 BentoML / FastAPI 单独）替代部分 LangGraph 节点

如以上信号出现，开新评估 ticket，不在本报告范围内自动转向。

---

## 9. 不在本评估范围

- LangSmith / LangFuse / Langfuse 选型（可观测性）— 单独评估
- RAG 框架选型（LightRAG / LlamaIndex / Haystack）— 已选 LightRAG，单独有方案
- 模型选型（qwen2.5:7b / GLM / Yi / 豆包）— 单独评估
- LiveKit vs 自建 SFU — 已选 LiveKit（`docs/architecture/voice_proxy_design.md`）
- 向量库选型（weaviate / pgvector / qdrant）— 已选 weaviate

---

## 10. 决策点 / 后续行动

### 10.1 本评估的决策建议（v1.1 调整）

| # | 建议 | 决策人 | 截止 | 状态 |
|---|---|---|---|---|
| 1 | 保留 LangGraph 作为 MOII AI 底座的**编排层** | 邓晖 + 肖仕华 | 5/15 | ✅ 邓晖已签 |
| 2 | 保留 Dify 作为 RAG 层（v8.0 混合架构合法存在）| 邓晖 | 5/15 | ✅ |
| 3 | 不主动迁移到 Coze/Dify 全栈 | 邓晖 + 肖仕华 | 5/15 | ✅ |
| 4 | **立刻 pin LangGraph 版本到 `>=0.4,<0.5`**（防 pip install 漂移到 1.x，先把环境锁死在 0.4-era）| 邓晖 | **5/14** | 🔴 followup PR |
| 4.1 | **单独立项升级 LangGraph 0.4 → 1.x**（一次性 review 升级，含 BC 改动）| 邓晖 | 6/1 | 🟡 follow-on（5/19 5-vip 合完后启动）|
| 5 | 跑 `pytest --cov` 补真测试覆盖率数字（v1.2 删除 §1.5 LOC 比）| 邓晖 / 陈洪印 | 5/19 | 🟡 followup |
| 6 | 12 个月内不重新评估，除非 §8 6 信号之一出现 | 邓晖 | — | ✅ |
| 7 | 跟踪 Coze Studio 演进（每季度看一次 star/release/生产案例）| 邓晖 | 季度 | 🟡 routine |

### 10.2 联动行动

- 本评估完成后，[架构边界分析](./bot8p_架构边界分析_v1.0_2026-05-12.md) 的 4 决策已经默认前提"LangGraph 留着"成立，无需重审。
- L4-B PoC（6 月初）的"3 边缘 + 1 中心"架构基于 LangGraph 自定义节点 + 自定义 LLM batch 接口，本评估同时认可这个技术选型。
- §8 信号 4（L4-B PoC 失败）触发时，**本评估自动进入重审队列**，并优先评估"Dify RAG 层扩展到部分 skill workflow"的分层补救方案。

---

## 11. 文档版本

| 日期 | 版本 | 变更 | 作者 |
|---|---|---|---|
| 2026-05-12 | v1.0 | 初版 — 现状盘点 + 7 维度评估 + 推荐 LangGraph + 迁移成本估算 | 邓晖 |
| 2026-05-12 | v1.1 | 3 轮自审修复 16 处问题：**(事实 4)** LangGraph v0.6→v1.2.0 / Coze Studio 11 月+20K star / "8 月投入"→6 周 / Dify 未完全迁出是分层架构；**(逻辑 8)** D7 删并入 §7 切换成本独立讨论 / D3 标注 MOII 特异 / 加权改 D4×2+D6×1.5 / 加 §4.4 LangGraph 3 致命问题 / D4 LangGraph 5 vs Dify 4 同分修正 / §7.3 时间线假设说明 / §1.5 LOC 比 vs 真覆盖率注解 / 加 §3.4 confirmation bias 声明；**(论域 4)** 加 §4.5/§5.4/§6.5 对偶审查 / §1.7 分层架构现状声明 / §8 加 3 内因触发信号 / §10.1 增 2 followup（pin 版本 + pytest --cov） | 邓晖 |
| 2026-05-12 | v1.2 | 4 轮自审修复 16 处问题：**(严重 4)** §7 人月 vs 日历月混淆（9 人月 = 4.5 日历月）/ LOC 数字自洽 12.6K 业务 + 4K 测试 = 16.6K（不是 16+4=20K）/ §1.6 "Dify 残留" → "Dify RAG 仍在运行" 一致 §1.7 / §3.4 对偶审查引用 §4.4 → §4.5 / §5.5 → §5.4；**(中度 6)** §10.1 决策 4 拆两步（先 pin 0.4 → 单独升级 1.x）/ §5.3 组合架构反驳挪到 §1.7 / §1.5 删 LOC 比 32.4% 数字 / §2.7 R7 重新定位（删 8 月 ≥10K LOC 倒推）/ §3.2 D6 ×1.5 加权理由去 confirmation bias / §4.4 #1 BC 节奏 PyPI 核实（0.4→1.2 13 月 6 minor，2026 H1 内 2 次非 4 次）；**(轻度 6)** §4.5 langgraph-platform 自托管选项补全 / §5.3 / §5.4 SaaS/Studio 拆分标注 / §5.4 模型一体化论点回应 / §4.5 vs §8 重审条件统一（100 家店并入 §8.2 信号 5）/ §7.2 团队熟练度措辞精化（不作留下来加分）/ §6.4 致命问题标题对称 | 邓晖 |
| 2026-05-13 | v1.3 | feiyu9090 第 1 轮 review (CHANGES_REQUESTED) 修复 4 findings：**(F1)** Dify license 从 "Apache 2.0" 修正为 "modified Apache 2.0 + multi-tenant 商业限制 + LOGO 版权保留"（curl raw LICENSE 核实），§6.2 D4 评分说明补 license 影响为 0 的论证（MOII 非 multi-tenant 商业 + 不暴露 Dify console UI）；**(F2)** pin 策略一致化：§4.3 风险表从 "pin >=1.0,<1.3" 改为两步走 "先 pin >=0.4,<0.5 → 单独升级 1.x"，跟 §10.1 决策 4/4.1 对齐；**(F3)** LangGraph star 数 12K → **31.9K**（reviewer 用 GitHub API 核实），§4.1 / §5.3 / §6.5 三处同步更新；**(F4)** §3.3 D3 重审触发表述从 "矩阵反转" 改为 "差距缩小但不反转，仍领先 12 分"，跟 §8.2 信号 4 实际推演一致 | 邓晖 |
