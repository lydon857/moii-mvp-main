bot8p 是否脱离 moii 架构：边界分析与共用底座定义 v1.0

> **制定日期**：2026-05-12
>
> ## 📚 姊妹文档（必读对照）
>
> | 文档 | 位置 | 关系 |
> |---|---|---|
> | **bot8p 平台化方案 v1.0** | `方案文档/bot8p_平台化方案_v1.0_2026-05-12.md` | 战略：L1-L5 产品演进 + 5/12-5/31 月度行动。**本边界分析是其战术展开**（4 层架构 + 12 项隔离 F1-F12 + 7 护栏）。 |
> | **5-vip 修复方案** | `5-vip-15-10-5-sleepy-fog.md`（唐超持有，待入仓）| bot8p 路由架构系统性修复方案，本文 F1-F5 跟它同窗口落地 |
> | **MOII 平台化方案 v1.0** | `方案文档/MOII_平台化方案_v1.0_2026-05-10.md` | C 端对偶方案 |
> | `docker-compose.yaml` | 项目根 | 实际部署形态 |
> | `langgraph-server/apps/` | 代码事实 | 当前实现基线 |
>
> **本方案核心论断**：bot8p **物理上** 沿用 moii 镜像和基础设施，**逻辑上** 必须有完整、可执行的"应用层 ↔ 底座"接口契约。

---

## 0. 结论先行（TL;DR）

**bot8p 不需要完全脱离 moii，但必须把"平台底座"和"应用层"的边界明确化并强制落实**。

当前 bot8p 看起来已经"独立"（独立容器、独立 `apps/bot8p/` 目录、独立前端、独立 LightRAG 实例），但**跨层共享 + 隐式默认值**让 bot8p 在事实上仍是 moii 的附属——5-vip 那 5 类根因里，3 类（根因 1/2/4）是**因为共享了 moii 的实现细节**而中招的。

| 维度 | 处置 | 理由 |
|---|---|---|
| 基础设施（LLM/DB/Redis/tracing/config） | ✅ **共用** | 纯技术适配层，业务无关，复用零代价 |
| 平台框架（graph 编排、tool/skill 注册、intent_cache） | ✅ **共用，但加注入点** | 业务无关骨架，但必须允许 app 注入自己的实现 |
| Pipeline 节点（dispatcher/executor/aggregator/responder） | ⚠️ **共用但 app-aware** | 框架级编排，可共用；但所有"业务默认值"必须由 app 注册而非硬编码 |
| **router / intake 节点** | ⚠️ **必须脱离** | 业务语义重灾区，5-vip 计划已确认 |
| **AgentState TypedDict 字段** | ⚠️ **必须脱离** | moii 顾客视角 enum + bot8p 店长视角字段共存会污染双方 |
| 业务数据模型（shop_facts vs memory_facts） | 🔴 **完全独立** | 抽象重叠 ≠ 业务等价，强行共表会限制双方演进 |
| 中心蒸馏服务（联邦学习） | 🔴 **完全独立**（新仓） | 平台化方案 §6.2 已明确，bot8p 7-8 月工程化时建 |
| Release / PR / 人力归属 | 🔴 **完全独立** | 唐超主线 bot8p，邓晖只 review 架构 |
| 镜像 / Dockerfile | ✅ **暂不分** | `APP=bot8p` env 切换的成本远低于多镜像运维 |
| 数据库实例 | ⚠️ **共实例分 schema**（短期）→ **分库**（L4-A 起） | `bot8p_audit_log` 寄居 moii 库是过渡态，shop_facts 起必须分 schema |

**一句话**：bot8p **物理上** 沿用 moii 镜像和基础设施，**逻辑上** 必须有完整、可执行的"应用层 ↔ 底座"接口契约。

---

## 1. 当前共享深度盘点（基于代码事实）

### 1.1 已经独立的部分（不需要再动）

| 项 | 位置 | 备注 |
|---|---|---|
| FastAPI 入口 | `apps/bot8p/main.py`（端口 8200） | 独立 lifespan，独立鉴权 `BOT8P_API_TOKEN` |
| Skills 目录 | `apps/bot8p/skills/{revenue_query, order_query, ...}` 9 个 | `set_skills_dir()` 隔离 |
| Tools 目录 | `apps/bot8p/tools/{manager, order, goods, config_write, knowledge_rag, auth}` | 完全独立的店长端工具集 |
| Prompts / agents | `apps/bot8p/prompts/`, `apps/bot8p/agents/` | 独立 persona/router 文档 |
| 容器 | `docker-compose.yaml:1880 langgraph-bot8p` | 独立镜像实例、独立端口、独立 OTel resource |
| 前端 | `bot8p_frontend/`（端口 5180） | 独立 nginx 静态托管 |
| RAG 后端 | `lightrag-bot8p:9622` | 与 moii 的 `lightrag:9621` 端口隔离 |
| 审计日志 | `bot8p_audit_log` 表 + `apps/bot8p/audit.py` | 表名独立（但寄居在 `DB_NAME=moii` 库里） |

### 1.2 共用但有泄漏 / 隐患的部分（必须收紧）

| # | 位置 | 现状 | 风险 |
|---|---|---|---|
| L1 | `apps/bot8p/tools/auth.py:30` | `from apps.moii.tools.http_helper import request_upstream` | 跨 app 直接 import = bot8p 仍依赖 moii 模块加载顺序；moii 重构 `http_helper` 会直接编译破 bot8p |
| L2 | `core/state.py:2` | 文件头注释 `MOOI v8 — LangGraph AgentState 定义` | AgentState 是 **moii 视角的 schema**；intent 字段值列出 `billing/fault/food/game/faq/multi/unknown`（顾客侧），bot8p 的 `revenue_query/order_query/...` 完全不在这个语义里 |
| L3 | `engine/intent_cache.py:22` | `_APP_NAME = os.getenv("APP", "moii")` | 默认 fallback 到 moii 是隐式静默 bug — bot8p 容器若漏配 `APP=bot8p` 会直接读 moii 的路由缓存（5-vip H1/H2 已识别） |
| L4 | `engine/nodes/router.py` | bot8p 跑 moii 的 router 节点 | 5-vip 根因 1：moii 顾客视角 few-shot 污染 bot8p 路由（修复进行中） |
| L5 | `engine/nodes/intake.py` | bot8p 跑 moii 的 intake | 5-vip 根因 4：店长根本没卡号还在调 `user.init`/`memory.get`（修复进行中） |
| L6 | `DB_NAME=moii` | 两个容器都连同一个库 | bot8p 表 `bot8p_audit_log` 寄居在 moii 库；后续 shop_facts/shop_episodes 起会越来越乱 |
| L7 | `engine/skill_loader.py register_app_persona` | bot8p main.py 已正确注册 `bot8p` persona | ✅ 已用 app-aware 设计；可作为其他模块的参考模板 |

### 1.3 完全独立的部分

- Skills 业务逻辑（reflexion / config_modify 等流程完全本地化）
- Tools 实现（manager.revenue / order.calc_price 都是独立的）
- Persona / 系统提示（`apps/bot8p/persona.md`）
- Fast-path（`apps/bot8p/fast_path.py`）
- 审计模式（bot8p 强审计；moii 不审计）

---

## 2. 把 5-vip 5 根因 + 平台化方案 L4-L5 演进归类到边界上

### 2.1 5-vip 的 5 类根因 — 哪些是"底座问题"哪些是"应用层问题"

| 根因 | 现象 | 归属 | 理由 |
|---|---|---|---|
| **1. bot8p 跑 moii 的 prompt** | `BOT8P_ROUTER_SYSTEM_HEADER` 只换第一行 | 🔵 底座设计问题 | engine/router 没有清晰的 "prompt 全权由 app 提供" 接口，只暴露了 1 行 header 注入点。修复方式：`set_router_node()` 让 app 注入整个节点 |
| **2. last_intent 永不持久化** | bot8p 跳过 `session_store` | 🟠 应用层 bug | session_store 本身是 app-agnostic 的，bot8p 没调用 = 应用层欠债 |
| **3. confidence 全部硬编码** | router 11 个 return 写死 0.85-1.0 | 🔵 底座设计问题 | confidence 本应是路由决策的信号通道，被硬编码成"无意义噪声"。修复策略：5-vip 决策本期不动，先加 decision_source 日志 |
| **4. 店长不需要的画像链路** | bot8p intake 调 `user.init`/`memory.get` | 🔵 底座设计问题 | engine/intake 把"加载顾客画像"做成了缺省行为，bot8p 没办法关闭 → 应改为 app 可注入自己的 intake |
| **5. tools.json 不强制** | LLM 越界调任何工具 | 🔵 底座设计问题 | tool_registry 不做 intent ↔ tool 归属校验，所有 app 都有这个问题，只是 moii 工具语义重叠少不容易触发 |

**重要观察**：5 类根因里 **4 类是底座设计问题**——底座本来就该把"app 可定制点"做出来。这强烈说明 bot8p 不能"完全脱离"——脱离了，这些底座问题在 moii 那边也修不掉；要做的是**把底座的 app 边界做厚**。

### 2.2 平台化方案各 L 阶段对架构的诉求

| 阶段 | 新增需求 | 边界 |
|---|---|---|
| L1 基本工具（已 80%） | 9 个 skill | 应用层 — 走现有 skill_loader |
| L2 异常告警（6 月） | 主动推送 + 阈值检测 + 定时任务 | **底座要扩**：现 engine 没有 cron/scheduler，需要在底座加 scheduler 框架；告警引擎本身是 bot8p 应用层 |
| L3 单店建议（6 月） | KPI 时序分析 + 规则引擎 | 应用层 — 新 skill |
| **L4-A 单店养成**（6 月 v0） | `shop_facts`/`shop_episodes`/`shop_kpi_daily` 三张表 | **必须独立**：抽象上跟 moii 的 `memory_facts` 像，但维度（店 + 店长）和写入策略完全不同；强行共表会迫使两边都妥协 |
| **L4-B 联邦学习+中心蒸馏**（6 月 PoC / 7-8 月工程化） | bot8p-distill-server（新仓） | **完全独立**：跟 langgraph-server 是两个云端服务；moii 完全不参与；本质上是 bot8p 独享的网络效应基础设施 |
| L4-C 营销自动化（9-10 月） | 模板库 + 文案海报生成 + 授权制发布 | 应用层 — 新 skill + 上游 API；fal.ai 等可作为新 provider 进底座 |
| L5 健康评估（Q4） | 月报 + 红黄灯 | 应用层 — bot8p 专属 |

**关键洞察**：从 L4-A 起，bot8p **业务数据模型** 必须独立。`shop_facts` 和 moii 的 `memory_facts` 表面上都是 KV，但 moii 关心"个体用户偏好"、bot8p 关心"店铺画像 + 店长决策风格"；写入时机、聚合粒度、检索方式、隐私边界、retention 策略全都不同。共表 = 用一个 schema 同时服务两套语义，会迫使任何一边的演进都要考虑另一边。

---

## 3. 推荐架构：4 层边界

```
┌─────────────────────────────────────────────────────────────────┐
│ L3 应用业务层（完全独立，每个 app 自己写）                       │
│   ├─ apps/moii/      C 端：billing / fault / food / game / faq │
│   └─ apps/bot8p/     B 端：revenue_query / order_query / ...   │
│       skills/  tools/  prompts/  agents/  services/  audit/    │
│       数据模型：memory_facts (moii) vs shop_facts (bot8p)       │
├─────────────────────────────────────────────────────────────────┤
│ L2 节点实现层（共用框架 + 应用注入实现）                         │
│   engine/nodes/                                                 │
│   ├─ dispatcher  ✅ 共用（业务无关编排）                         │
│   ├─ executor    ✅ 共用                                         │
│   ├─ aggregator  ⚠️ 共用，但 app 可注入后置 sanity check         │
│   ├─ responder   ✅ 共用                                         │
│   ├─ router      🔴 app 必须注入自己的（5-vip 计划进行中）        │
│   └─ intake      🔴 app 必须注入自己的（5-vip 计划进行中）        │
├─────────────────────────────────────────────────────────────────┤
│ L1 平台框架层（共用，业务无关骨架）                              │
│   engine/                                                       │
│   ├─ graph.py            状态图编排 + set_xxx_node 注入点         │
│   ├─ tool_registry.py    工具注册 + intent_categories 隔离        │
│   ├─ skill_loader.py     skill 装配 + set_skills_dir 隔离          │
│   ├─ intent_cache.py     路由缓存 + APP namespace 强制断言         │
│   ├─ post_process.py     后置处理流水线                            │
│   └─ guardrail.py        通用护栏                                  │
├─────────────────────────────────────────────────────────────────┤
│ L0 基础设施层（绝对共用，纯技术适配）                            │
│   core/                                                         │
│   ├─ llm.py              LLM 抽象（Ollama / DeepSeek / 豆包 / Claude）│
│   ├─ db_pool.py          asyncpg 连接池                            │
│   ├─ redis_client.py     Redis 适配                                │
│   ├─ config.py           env var 加载                              │
│   ├─ tracing.py          OTel / Langfuse                          │
│   ├─ cost_tracker.py     成本核算（按 APP 维度分桶）                │
│   └─ circuit_breaker.py  熔断                                      │
└─────────────────────────────────────────────────────────────────┘

外部独立服务（不在 langgraph-server 仓内）：
  ├─ bot8p-distill-server/  （新仓，L4-B 工程化后建）
  │     中心蒸馏 + 联邦平均 + 能力包下发
  └─ MOII platform_sync/    （moii 现有的"用户画像同步"独立服务）
```

### 3.1 4 层的判定原则

| 层 | 进入条件 | 出现 app 名字算违反？ |
|---|---|---|
| L0 | 不依赖任何业务概念 | ❌ 绝对违反 |
| L1 | 提供机制，不固化策略 | ❌ 违反；只允许 `app: str` 作为 namespace 参数 |
| L2 | 编排框架；行为由 app 注入物决定 | ⚠️ 允许 `if app == "..."` 但必须有 issue 记录"待重构为注入点" |
| L3 | 业务实现 | ✅ 每个 app 自己的目录 |

### 3.2 数据库边界（独立讨论）

| 实例 | 库 | Schema | 表 | 归属 |
|---|---|---|---|---|
| `db_postgres` | `moii` | `public` | `memory_facts`, `langgraph_sessions`, `escalate_events`, ... | moii |
| `db_postgres` | `moii` | `public` | `bot8p_audit_log` | bot8p（**寄居中**） |
| `db_postgres` | `bot8p`（待建） | `public` | `bot8p_audit_log`, `shop_facts`, `shop_episodes`, `shop_kpi_daily` | bot8p |

**短期**（5 月 #92 合并前）：保持现状，bot8p_audit_log 在 moii 库可接受。
**L4-A 启动前**（6 月初）：必须切到独立 `bot8p` 库；shop_facts 三表绝不能进 moii 库。Migration 路径：先建 bot8p 库 → 在 lifespan 里 ensure bot8p_audit_log → drop moii 库里的 bot8p_audit_log。

---

## 4. 必须做的 12 个具体隔离项

### 4.1 紧急（与 5-vip 修复同窗口完成，本期 PR）

| # | 改动 | 文件 | 类别 |
|---|---|---|---|
| **F1** | 把 `apps/moii/tools/http_helper.py` 提升到 `engine/upstream_http.py`（或 `core/`），bot8p auth.py 改 import 此处 | `apps/bot8p/tools/auth.py:30` | 消除跨 app import |
| **F2** | `engine/intent_cache.py:22` 删掉 moii fallback，APP 未设直接 raise；bot8p main.py lifespan 加 `APP=bot8p` 硬断言（5-vip H1/H2） | `engine/intent_cache.py`, `apps/bot8p/main.py` | 防隐式 namespace 污染 |
| **F3** | `engine/graph.py` 加 `set_router_node` / `set_intake_node` 注入函数（5-vip A1） | `engine/graph.py` | 节点注入框架 |
| **F4** | 新建 `apps/bot8p/nodes/router.py` 和 `apps/bot8p/nodes/intake.py`（5-vip A2/D1） | `apps/bot8p/nodes/` | 业务节点脱离底座 |
| **F5** | `engine/tool_registry.py` 加 `intent_categories` 字段 + `execute_tool(intent=...)` 校验（5-vip E1/E2） | `engine/tool_registry.py` | 工具白名单从声明升级为运行时强制 |

### 4.2 准备 L4-A（6 月初前完成）

| # | 改动 | 文件 | 类别 |
|---|---|---|---|
| **F6** | AgentState 改为 base + extension 结构：`BaseAgentState`（messages/conversation_id/session_id 等基座字段）+ `MoiiAgentState`（intent enum 顾客侧 / paper_id / user_memory）+ `Bot8pAgentState`（intent enum 店长侧 / shop_id / last_clarify_query / recent_turns）；TypedDict total=False + Union | `core/state.py` 拆 → `core/state_base.py` + `apps/{moii,bot8p}/state.py` | 防止双方 schema 互相污染 |
| **F7** | 切独立 bot8p 库；DB_NAME 从 env 取（bot8p 容器配 `DB_NAME=bot8p`） | `docker-compose.yaml`, `apps/bot8p/main.py` lifespan | 数据隔离 |
| **F8** | bot8p 容器加 cost_tracker app 维度 tag，langfuse trace 按 APP 分桶 | `core/cost_tracker.py`, `core/tracing.py` | 成本/可观测性按 app 切片 |
| **F9** | session_store 的 PERSIST_FIELDS 按 app 切（moii 不必持久化 last_clarify_query；bot8p 不必持久化 user_memory） | `memory/session_store.py` | 防字段污染 |

### 4.3 准备 L4-B（6 月 PoC 后再做，conditional）

| # | 改动 | 文件 | 类别 |
|---|---|---|---|
| **F10** | 新建 `bot8p-distill-server/` 独立仓库 | 新仓 | 中心蒸馏服务完全独立 |
| **F11** | `apps/bot8p/instinct/` 新模块（边缘 instinct 采集/上传/能力包下载） | `apps/bot8p/instinct/` | 边缘节点能力 |
| **F12** | 共用 LLM 抽象层加 batch / async-generate 接口（蒸馏服务大批量调用需要） | `core/llm.py` | 底座扩接口（不破坏 moii） |

---

## 5. 何时考虑"完全分仓 / 分镜像"

**当前不分** 的理由：
- 镜像 = 同一个 Dockerfile + `APP` env 切换，部署成本极低
- 仓库 = 单仓多 apps，跨 app 重构（如 F1 把 http_helper 提升）可以原子提交
- 底座升级（如 LLM provider 切豆包）一个 PR 覆盖两个 app

**触发分仓的临界条件**（任一满足即考虑）：
1. bot8p 的 release 节奏与 moii 频率冲突明显（如 bot8p 周发，moii 月发，CI/CD 频繁打架）
2. bot8p 团队（唐超主线）规模 ≥3 人，独立做 PR review 流程
3. 底座升级中有一边长期落后（如 moii 卡在某老版 langgraph，bot8p 想升）
4. 蒸馏服务（bot8p-distill-server）反向引用 langgraph-server 内部模块（说明边界已模糊）

**触发分镜像的临界条件**：
1. bot8p 加入的新依赖（如 fal.ai SDK / 联邦学习 lib）让镜像体积膨胀 > 30%，moii 容器跟着变胖不划算
2. bot8p 需要特殊 base image（如 CUDA 镜像跑本地推理）

**预测**：分镜像 9-10 月（L4-C 海报生成大概率引入图像生成依赖）；分仓时间点更晚或永不（取决于团队规模与节奏冲突，平台化方案 §10 的路线图按 1.5 人力推进，暂不到分仓临界点）。

---

## 6. 防"bot8p 沦为 MOII 附属"的护栏

bot8p **形式上的独立**已经完成，**精神上的独立**靠这 7 条护栏：

| # | 护栏 | 落地方式 |
|---|---|---|
| **P1** | 任何 PR 修改 `engine/*` 或 `core/*` 必须同时跑两边的测试 | CI 矩阵：`pytest tests/` × `[APP=moii, APP=bot8p]` |
| **P2** | bot8p 的产品需求 / 路线图独立沉淀，不附属于 moii 的 PRD | `docs/project-management/bot8p_*.md` 独立目录；本文档 + 平台化方案 v1.0 是源头 |
| **P3** | bot8p 的 release notes / VERSION 独立 | 现共用 git tag；L4-A 启动时分独立 changelog |
| **P4** | 上游 API（13 接口 + 后续 U1-U13）需求由 bot8p 直接提，不走 moii 团队过桥 | 平台化方案 §13.5 已明确（侯惠婕对接） |
| **P5** | bot8p 的成本 / 调用量 / 错误率独立监控盘 | Langfuse / Grafana 按 `service.name=langgraph-bot8p` 过滤 |
| **P6** | bot8p 的人力归属、OKR、KPI 独立 | 唐超主写、邓晖只 review 架构（平台化方案 §九） |
| **P7** | bot8p 的护城河叙事独立 — "懂行业（网络效应）" vs moii 的 "懂用户（个体记忆）" | 平台化方案 §1.2 / §七 已论证 |

**关键判定**：当外部问"bot8p 是什么"时，**答案不能以 moii 为前缀**。"它是 moii 的店长端"是附属答法；"它是网吧业的 AI 经营合伙人，跟 MOII C 端共用底座"是独立答法。本文档的所有边界设计都为后一种叙事服务。

---

## 7. 与 5-vip 修复方案的关系

5-vip-15-10-5-sleepy-fog.md 是**战术修复**（修 5 类根因 + 价格 bug），本文档是**战略边界**（定义哪些是底座问题哪些是应用层问题，让后续不再出现同类系统性 bug）。

| 5-vip 改动 | 本文档对应 | 是否同窗口完成 |
|---|---|---|
| A. bot8p 专属 router | F3 + F4 | ✅ 同窗口 |
| B. session 持久化 | 应用层补欠债 | ✅ 同窗口 |
| C. confidence 日志 | 准备数据，后期决策 | ✅ 同窗口 |
| D. bot8p 专属 intake | F3 + F4 | ✅ 同窗口 |
| E. 工具白名单 | F5 | ✅ 同窗口 |
| F. manager.revenue 校验 | 应用层 | ✅ 同窗口 |
| G. 价格防御 | 应用层 | ✅ 同窗口 |
| H. namespace 强制 | F2 | ✅ 同窗口 |
| J. clarify 多轮 | 应用层 + F6 预热（AgentState 拆分） | ⚠️ J6 触及 AgentState，应配合 F6 一起做 |

**强烈建议**：5-vip 的 J 节（last_clarify_query/recent_turns 写进 `core/state.py` AgentState）**先不做**，等 F6 把 AgentState 拆完再补 bot8p 端的字段。否则会进一步污染共享 schema，把后续拆分难度推高。

---

## 8. 行动清单（按优先级）

### Now（本期 PR，跟 5-vip 一起合，目标 5/19）

- [ ] F1 — `http_helper` 提升到 engine/core（消除 `apps.bot8p.tools.auth` → `apps.moii.tools.http_helper` 跨 app 依赖）
- [ ] F2 — intent_cache APP fallback 改 raise + bot8p lifespan 硬断言
- [ ] F3 + F4 — graph.py 注入点 + bot8p 专属 router/intake（与 5-vip A1/A2/A4/D1 合并）
- [ ] F5 — tool_registry intent_categories 强制（与 5-vip E 合并）
- [ ] **F6 — AgentState 拆为 `AgentStateMoii` / `AgentStateBot8p`**（5/12 决策上移到 Now 窗口，stack on 5-vip）

### 5/20-5/26 F7 启动窗口（邓晖单独 PR，方案 B 锁顺序）

- [ ] **F7 — `langgraph-server/apps/bot8p/` 独立目录骨架**（比原计划早 1.5 周）
  - 前置 1：唐超 B3 上游接口 PRD 5/15 前出
  - 前置 2：5/12-5/19 唐超不碰 `apps/moii/main.py` / `engine/router.py` / `AgentState`（代码冻结）
  - 内容：`apps/bot8p/main.py` 占位 + `apps/bot8p/engine_overrides/__init__.py` + 把现有 bot8p 路由从 moii.main 挪过去
  - 5/26 唐超解冻，开始在 `apps/bot8p/` 下开发

### 6 月初（L4-A 启动前）

- [ ] F8 — cost_tracker / tracing 按 APP 分桶
- [ ] F9 — session_store PERSIST_FIELDS 按 app 切
- [ ] **F10 — 新建 `bot8p-distill-server` 独立仓 + PoC notebook 进仓**（5/12 决策上移，原 7-8 月）
- [ ] **VERSION 分仓**：`apps/moii/VERSION` = `v1.0.0`，`apps/bot8p/VERSION` = `v0.4.0`，git tag 也分（`v1.0.0-moii` / `v0.4.0-bot8p`）

### 7-8 月（L4-B 工程化时）

- [ ] F11 — 边缘 instinct 模块
- [ ] F12 — LLM 抽象加 batch 接口

### 持续

- [ ] P1 — CI 矩阵双 app 跑测试
- [ ] P2-P7 — 独立产品/release/上游对接/监控/人力/叙事

---

## 9. 决策点（已于 2026-05-12 由邓晖锁定）

| # | 决策项 | 决策 | 锁定理由 |
|---|---|---|---|
| 1 | F6（AgentState 拆分）放在 5-vip 同窗口还是单独 PR？ | ✅ **和 5-vip 同窗口** | J6 已经要碰 AgentState，顺便拆完省后续重构。5-vip 这一期 PR 会多 ~300 行 diff，可接受 |
| 2 | F7（独立 bot8p 库）启动时间？ | ✅ **5/20 启动**（比默认建议 6/1 早 1.5 周，方案 B：锁顺序避冲突）| 不和 5-vip / F6 同窗口塞 review。**约束**：5/12-5/19 唐超只写 B3/B4 PRD + #92 review fix（限定 `apps/bot8p/skills/` 范围），不碰 `apps/moii/main.py` 和 `AgentState` |
| 3 | F10（独立蒸馏仓）何时建空仓？ | ✅ **6 月初 PoC 时一并建** | PoC 代码本身就该进这个仓，避免空仓 1 个月让人怀疑做不做 |
| 4 | bot8p 是否要独立 VERSION / changelog？ | ✅ **L4-A 启动时分**（6/1 同 F7） | v0.4.0-bot8p / v1.0.0-moii 分开 tag，B/C 端商业节奏正式解耦 |

### 9.1 锁定决策对 §8 行动清单的影响（方案 B：锁顺序避冲突）

**5/12-5/19 唐超代码冻结窗口**（避免和邓晖在 `apps/moii/main.py` / `AgentState` 撞车）：
- 唐超本周只写：B3 上游接口 PRD（5/15 前出）/ B4 schema 设计稿 / B5 review 本方案
- 唐超 #92 review fix 必须限定在 `apps/bot8p/skills/` 范围内，**不碰** `apps/moii/main.py` / `engine/router.py` / `engine/intake.py` / `AgentState`
- 若 #92 fix 必须改这些文件 → 拆出来等 5-vip 合完后再做

**Now 窗口（邓晖主导，5/12-5/19）**：
- 5-vip 5 根因 J1-J6 全合（已含 F1-F5）
- F6 AgentState 拆分 `AgentStateMoii` / `AgentStateBot8p`（stack on 5-vip，5/19 合）

**5/20-5/26 F7 启动窗口（邓晖单独 PR）**：
- 建 `langgraph-server/apps/bot8p/` 目录骨架（`main.py` + `engine_overrides/__init__.py`）
- 把 bot8p 路由从 `apps/moii/main.py` 搬到 `apps/bot8p/main.py`
- 唐超 review，不动代码

**5/26+ 唐超解冻**：
- 唐超在 `apps/bot8p/` 目录下正常开发 L4-A 内容（shop_facts 等）

**6/1 窗口同步落**：
- F10 蒸馏仓 `bot8p-distill` 空仓 + PoC notebook 进仓
- VERSION 分仓：`langgraph-server/apps/moii/VERSION` = `v1.0.0`，`langgraph-server/apps/bot8p/VERSION` = `v0.4.0`，git tag 也分开（`v1.0.0-moii` / `v0.4.0-bot8p`）

### 9.2 节奏风险与缓解

| 风险 | 缓解 |
|---|---|
| 5-vip + F6 同窗口 review 堵单（陈洪印 1 人 SLA 24h × 4-5 PR） | F6 拆为独立 PR stack on 5-vip，review 并行；优先级 J1>J2>...>F6 |
| 唐超 B3 PRD 拖到 5/22 才出，F7 没 input | 5/13 立刻 ping 唐超确认 B3 能否 5/15 出。若不能，F7 顺延到 5/26+ |
| AgentState 拆完后 J6 (FSM) 已合的代码需要回头改 state 访问 | 顺序锁定：先合 F6 → 再合 J6（不可反向） |
| 唐超 5/12-5/19 冻代码可能心理上感觉被边缘化 | 邓晖 5/13 同步：冻的是 main.py / state 不是 bot8p；PRD 写好后 5/26 解冻就有 `apps/bot8p/` 独立空间，反而是为他清场 |

---

## 10. 不在本文档范围

- 具体的 SQL schema 设计（`shop_facts` 等三表的列定义）—— 唐超 5/15 前出（平台化方案 B3）
- bot8p 上游接口 PRD（U1-U13）—— 唐超 5/22 前出（平台化方案 §13.5）
- L4-B PoC 实现细节 —— 邓晖 6 月初出（平台化方案 §4.5.4）
- 联邦学习 / 差分隐私的数学/合规细节 —— 留 RFC

---

## 11. 文档版本

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-05-12 | v1.0 | 初版 — 基于 5-vip 修复方案 + 平台化方案 v1.0 + 代码事实盘点，定义 4 层边界 + 12 个隔离项 + 7 条防附属化护栏 |
| 2026-05-12 | v1.1 | §9 4 决策锁定（邓晖）：F6 同窗口 / F7 提前到 5/19 / F10 6 月初 / VERSION L4-A 同时分。§8 行动清单按新决策重排（F6 上移 Now / F7 上移 5/19 / F10 上移 6 月初） |
| 2026-05-12 | v1.2 | F7 时机调整：方案 B 锁顺序避冲突 — 5/12-5/19 唐超代码冻结（只写 PRD），5/16-5/19 邓晖合 5-vip + F6，5/20-5/26 邓晖单独 PR 做 F7，5/26 唐超解冻进 `apps/bot8p/`。§9.2 节奏风险表更新 |
