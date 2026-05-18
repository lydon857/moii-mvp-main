# MOII C 端云端平台架构稿 v0.1（草稿）

> **状态**：🟡 **草稿，待 5/15 跟唐超 + 肖仕华 review**（本文件 2026-05-13 草拟入库 PR #108，文件名带 5/14 是"目标定稿日"约定，与 bot8p §4.5 / 决策纪要保持节奏一致）
> **草稿日期**：2026-05-13（**目标定稿日 2026-05-14 跟唐超 review 后**）
> **作者**：邓晖（@MouXiaoJun，Tech Lead）
> **目的**：跟 [bot8p 中心蒸馏服务 §4.5](./bot8p_平台化方案_v1.0_2026-05-12.md) 对偶，规划 MOII C 端的云端平台（用户数据上报 → 蒸馏个性化策略包 → 下发 N 家店 MOII 边缘节点）
> **决策性质**：架构稿 v0.1，**最小闭环 PoC 范围**，alpha 阶段等 PoC 验证后另写 v1.0
>
> ## 📚 姊妹文档
>
> | 文档 | 位置 | 关系 |
> |---|---|---|
> | bot8p 平台化方案 v1.0 §4.5 | `方案文档/bot8p_平台化方案_v1.0_2026-05-12.md` | **B 端云端对偶**，架构大致一样可复用 |
> | bot8p 架构边界分析 v1.0 | `方案文档/bot8p_架构边界分析_v1.0_2026-05-12.md` | F12 隔离项 + 4 决策锁定 |
> | MOII 平台化方案 v1.0 | `docs/plans/current/MOII_平台化方案_v1.0_2026-05-10.md` | L4 AI 个性化养成 + L4.5 跨网吧漫游 |
> | L4 Agent 动作流架构稿 v0.1 | `方案文档/L4_Agent动作流架构稿_v0.1_2026-05-13.md` | 边缘端动作流，蒸馏的策略包要注入这里 |
> | AgentState 拆类 ADR-0001 | `docs/architecture/decisions/0001-agentstate-split.md` | BaseState/MoiiState 拆分，云端按 app_id 分流的基础 |

---

## 0. 决策摘要（先行）

1. **架构跟 bot8p §4.5 对偶 + 大致一样**：接收层 / 数据 lake / 训练 pipeline / 蒸馏框架 / 下发 API 全部**模板化共用**（节省 ~50% 工程量）
2. **部署分开**：MOII 云端跟 bot8p 云端各自独立服务（边缘端门店自部署已分开 → 云端跟边缘对齐）
3. **业务分开**：蒸馏的内容不一样
   - **bot8p 云端**：营销 / 成本 / 会员 / 风险 4 类经营能力包（给店长）
   - **MOII 云端**：同问异答策略 / 主动触发策略 / 画像采集策略 / 响应风格策略 4 类个性化策略包（给用户）
4. **PoC 节奏**：跟 bot8p §4.5.4 同步取（**6 月下半月**），不晚不超前 — 复用基建框架
5. **共用 codebase**：建议建一个 `xiaomo-cloud-platform`（**新仓库或同 monorepo 子目录**）容纳两套云端，shared/ 共用基建 + apps/ 业务分开
6. **cross-app bridge 不在本稿范围**：bot8p PoC + MOII PoC 各自通过后，9 月+ 再决定要不要建 cross-app bridge service

---

## 1. 背景：为什么需要 MOII C 端云端

### 1.1 MOII 平台化方案 §L4 的隐藏需求

[MOII 平台化方案 §L4](./MOII_平台化方案_v1.0_2026-05-10.md) 写明项目核心 KPI（吴总原话）：

> "5 个用户问同一个问题：第 1 天回答相同，第 30 天 80% 都不一样。"

这暗示**单店内 MOII 学习单用户**只是起点。完整愿景需要：

- 跨网吧用户漫游（L4.5，方案 §6.3 提过）：用户在 A 店养的画像，到 B 店还能用
- 用户群体学习：N 个用户的 S1/S3/S4 闭环数据 → 蒸馏成"用户类型 → 最优策略"映射
- 隐式画像云端构建：从 cross-site 行为推断的画像（单店数据量不够）

这些都需要**云端**承接。

### 1.2 跟 bot8p §4.5 同样的网络效应公式

```
单用户决策力 = f(本用户历史样本)                ← 起点（小样本）
              ↓ 接入 MOII（边缘学习开启）
单用户决策力 = f(本用户样本 + 中心下发策略包)    ← 边缘 + 蒸馏知识
              ↓ 触发飞轮
N 用户上报 instinct → 中心蒸馏更强策略包 → 下发回所有 MOII 节点 →
所有用户体验提升 → 续费率上升 → 更多用户加入 → instinct 池子更大 → 蒸馏更强
```

这跟 bot8p §4.5.6 公式**完全同构**，只是把"店"换成"用户"。

### 1.3 为什么跟 bot8p 云端架构复用

MOII C 端和 bot8p B 端虽然业务面不同，但**云端工程问题完全一样**：

| 工程问题 | bot8p 云端 | MOII 云端 |
|---|---|---|
| 接收来自 N 个部署点的脱敏数据 | ✅ | ✅ |
| 数据 lake 存储 + 联邦平均 | ✅ | ✅ |
| 用 Claude/豆包 做蒸馏 | ✅ | ✅ |
| 能力包版本管理 + 灰度下发 | ✅ | ✅ |
| 差分隐私 + opt-in 三道防线 | ✅ | ✅ |
| 在 holdout 节点上回测 | ✅ | ✅ |

**只有"蒸馏什么内容 / 能力包格式 / 注入到边缘哪里" 这三层是 app 特定的**。

---

## 2. 架构图（跟 bot8p §4.5.1 对偶）

```
┌──────────────────────────────────────────────────────────────┐
│           MOII C 端中心蒸馏服务（cloud）                       │
│  ┌────────────────────────────────────────────────────────┐│
│  │ 1. 聚合层  接收各店 MOII instinct / embedding 上报（脱敏）││
│  │ 2. 蒸馏层  用 Claude/豆包 从 N 用户共性中蒸馏策略包       ││
│  │            ├─ 同问异答策略包（按用户类型选不同候选）      ││
│  │            ├─ 主动触发策略包（健康/消费/内容/余额 4 类）  ││
│  │            ├─ 画像采集策略包（从行为推断隐式画像）        ││
│  │            └─ 响应风格策略包（年龄 / 性别 / 兴趣调整 tone）││
│  │ 3. 版本管理 + 灰度下发                                  ││
│  │ 4. 安全聚合 / 联邦平均 / 差分隐私                       ││
│  └────────────────────────────────────────────────────────┘│
│         ↓ 下发策略包（每周/触发）  ↑ 上传 instinct（实时）     │
└──────────────────────────────────────────────────────────────┘
   ┌────────┐  ┌────────┐  ┌────────┐  ┌────────┐  ← 边缘节点
   │店A MOII │  │店B MOII │  │店C MOII │  │店N MOII │
   │ 本地学习 │  │ 本地学习 │  │ 本地学习 │  │ 本地学习 │
   │ memory_  │  │ memory_  │  │ memory_  │  │ memory_  │
   │ facts    │  │ facts    │  │ facts    │  │ facts    │
   │ instincts│  │ instincts│  │ instincts│  │ instincts│
   │ + 策略包  │  │ + 策略包  │  │ + 策略包  │  │ + 策略包  │
   └────────┘  └────────┘  └────────┘  └────────┘
        │             │             │             │
        └─────────────┴─────────────┴─────────────┘
                跨店用户身份联通（L4.5 漫游）：paper_id
```

跟 [bot8p §4.5.1 架构图](./bot8p_平台化方案_v1.0_2026-05-12.md) 区别仅在：
- 边缘节点是 MOII 不是 bot8p
- 边缘存储是 memory_facts 不是 shop_facts
- 蒸馏内容是"个性化策略包"不是"经营能力包"
- 加了 L4.5 跨网吧 paper_id 联通线

---

## 3. 边缘节点职责（每家网吧 MOII）

跟 bot8p §4.5.2 对偶：

- **本地存储**：`memory_facts` / `memory_episodes`（用户行为事件日志，**待建表**）/ `memory_kpi_daily`（用户级 KPI 时序，**待建表**）
- **本地学习**：从用户交互累积 `instincts`（情境 → 用户响应 → 反馈 三元组，类似 ECC `continuous-learning`）
  - S1 同问异答闭环：同 question → 选 policy → 用户反馈（接受/拒绝/调整）
  - S3 主动触发反馈：嗅探后注入提醒 → 用户是否采纳
  - S4 反向训练反馈：用户显式"记住" → 后续是否生效
- **上传**：定期上报 instinct 摘要 / embedding（**不传原始对话，传脱敏后的语义表示**）
- **下载**：拉取最新蒸馏策略包，跟本用户画像结合 → 个性化响应

**待建表（边缘端）**：
- `memory_episodes`（用户行为事件日志，类比 bot8p `shop_episodes`）
- `memory_kpi_daily`（每用户每日 KPI 时序，类比 bot8p `shop_kpi_daily`）—— 这俩可能跟 5/25-5/26 唐超 task #451 三表 schema 一起设计，**邓晖 review**

---

## 4. 云端服务职责

跟 bot8p §4.5.3 对偶：

- **聚合**：联邦平均 + 安全聚合（防单用户数据泄露）
- **蒸馏**：用大模型从聚合 instinct 中提炼**结构化策略包**（YAML / SKILL.md / Prompt 模板任一）
- **验证**：在 holdout 用户上回测效果（"用了策略包 vs 没用"对比）
- **下发**：根据各用户画像差异化推送（保守用户推稳健策略，激进用户推探索性策略）

---

## 5. PoC 验证（**2026-06 下半月**，跟 bot8p §4.5.4 同步取）

### Scope：**S1 同问异答策略学习**（最简单、数据闭环最短）

| 阶段 | 内容 |
|---|---|
| 边缘 | 3 个模拟用户，各跑 10 条 S1 闭环 `memory_episodes`（同 question → policy → 反馈） |
| 中心 | 用 Claude 把 30 条 episode 蒸馏成 1 个结构化"用户类型 → 策略偏好" 包 |
| 下发 | 策略包推回边缘，在第 11 条新 question 决策上应用 |
| 验证 | 策略包应用 vs 原始 memory_facts 查询，S1 异答相关度是否提升 |

### 5 个关键技术问题（**PoC 必须回答，跟 bot8p §4.5.4 完全对偶**）

1. **instinct / episode 的表示形式**？JSON / NL / embedding？（跟 bot8p PoC 拉同一个决定即可）
2. **蒸馏输入 schema**？（一批 episode + 用户画像 + 元数据）
3. **蒸馏输出 schema**？ECC SKILL.md 同款 / 自定义 YAML 规则集 / RAG 文档 / Prompt template
4. **下发后边缘如何"使用"策略包**？
   - prompt 注入（dispatcher 多候选 prompt 调用时套）
   - 工具行为改造（routing 权重）
   - **新决策点**：是否需要修改 L4 动作流 ActionDef（参考 [L4 动作流架构稿 v0.1 §2.3](./L4_Agent动作流架构稿_v0.1_2026-05-13.md)）
5. **小样本（3-5 用户）聚合稳定性**？联邦平均够吗？要不要差分隐私？

**注**：1-3 跟 bot8p PoC 同一组 5 问题，**两边可以共用 PoC 决定**，节省一半 review 工作量。

---

## 6. 数据合规三道防线（**完全同 bot8p §4.5.5**）

1. **用户明确 opt-in**：MOII 注册流程加单独勾选「我愿意贡献脱敏行为数据，换取个性化策略增强」
2. **聚合脱敏**：单用户数据不出本店；只上传 instinct embedding + 聚合统计
3. **互惠机制**：不贡献 → 只能用通用策略（L1-L3 默认行为保留）；贡献 → 解锁个性化策略包

**额外约束（MOII 比 bot8p 更严格）**：
- C 端用户健康数据（demographics + health 维度，T1 #96）按 **PIPL Art.28** 属敏感个人信息
- 健康数据**不上传云端**，只上传 derived embedding（不含原始数值）
- 法务 review 必走（肖仕华 5/22 决策项之一）

---

## 7. 网络效应公式（用户版）

```
单用户决策力 = f(本用户历史 memory_facts)        ← 起点（小样本）
              ↓ 接入 MOII（边缘学习开启）
单用户决策力 = f(本用户 facts + 中心下发策略包)  ← 边缘 + 蒸馏知识
              ↓ 触发飞轮
N 用户上报 instinct → 中心蒸馏更强策略包 → 下发回所有 MOII →
所有用户 S1 异答相关度↑、S3 触发命中率↑、S4 写入精度↑ → 续费率↑ →
更多用户加入 → instinct 池子更大 → 蒸馏更强
```

跟 [bot8p §4.5.6 网络效应公式](./bot8p_平台化方案_v1.0_2026-05-12.md) 完全同构。

---

## 8. 跟 bot8p 云端的关系：**架构复用 + 部署/业务分开**

### 8.1 复用的组件（推荐建 shared/ 共用库）

```
xiaomo-cloud-platform/（新仓库 or moii-mvp/cloud-platform/）
├── shared/                          ← 两个 app 共用
│   ├── ingest/                      ← 接收 API gateway（按 app_id 路由）
│   │   ├── api.py                   ← FastAPI 暴露
│   │   ├── auth.py                  ← opt-in 验证
│   │   ├── desensitize.py           ← 脱敏 pipeline
│   │   └── audit.py                 ← 上报留痕
│   ├── lake/                        ← 数据存储抽象
│   │   ├── pg_writer.py             ← Postgres 落库
│   │   ├── s3_writer.py             ← S3/Parquet 长期归档
│   │   └── schemas/                 ← episode / instinct schema 共用
│   ├── pipeline/                    ← 训练 pipeline 框架
│   │   ├── airflow_dags/            ← DAG 模板
│   │   ├── distill_base.py          ← 蒸馏 base class
│   │   └── validator_base.py        ← holdout 验证 base
│   ├── capability/                  ← 能力包仓库
│   │   ├── registry.py              ← 版本管理 + 灰度
│   │   ├── format/                  ← YAML / SKILL.md / RAG 三种格式
│   │   └── distribute.py            ← 下发 API
│   ├── federation/                  ← 联邦学习算法
│   │   ├── fed_avg.py
│   │   ├── differential_privacy.py
│   │   └── secure_aggregate.py
│   └── compliance/                  ← 合规审计框架
│       ├── opt_in_check.py
│       └── policy_engine.py
├── apps/
│   ├── moii/                        ← MOII C 端云端业务
│   │   ├── distill/
│   │   │   ├── s1_strategy.py       ← 同问异答策略蒸馏
│   │   │   ├── s3_trigger.py        ← 主动触发策略蒸馏
│   │   │   ├── profile_implicit.py  ← 隐式画像蒸馏
│   │   │   └── response_style.py    ← 响应风格蒸馏
│   │   ├── capability_format.py     ← MOII 策略包格式
│   │   └── deploy/                  ← MOII 云端部署配置
│   └── bot8p/                       ← bot8p B 端云端业务
│       ├── distill/
│       │   ├── marketing.py
│       │   ├── cost_control.py
│       │   ├── member_ops.py
│       │   └── risk_alert.py
│       ├── capability_format.py     ← bot8p 能力包格式
│       └── deploy/                  ← bot8p 云端部署配置
└── tests/
```

### 8.2 独立的组件清单

- **业务蒸馏逻辑**（apps/{app}/distill/）— 不共用
- **能力包格式**（apps/{app}/capability_format.py）— 不共用
- **部署配置 / docker-compose** — 各自独立服务
- **审核流程**（如 L5 应用市场审核仅 MOII 用）— 不共用

### 8.3 部署拓扑

```
┌─────────────────────┐  ┌─────────────────────┐
│ MOII Cloud Service   │  │ bot8p Cloud Service  │
│ (apps/moii/+shared/) │  │ (apps/bot8p/+shared/)│
│ 部署独立 / DB 独立   │  │ 部署独立 / DB 独立   │
│ 监控独立 / 合规独立  │  │ 监控独立 / 合规独立  │
└─────────────────────┘  └─────────────────────┘
        ↑                          ↑
        │ paper_id 上报             │ shop_id 上报
        │                          │
   ┌──────────┐              ┌──────────┐
   │ N家店     │              │ N家店     │
   │ MOII 边缘 │              │ bot8p 边缘│
   └──────────┘              └──────────┘
```

---

## 9. 跨网吧用户漫游 L4.5（之前 task #407 提过 6/22）

L4.5 是 MOII 云端的**第一个落地能力**（跨网吧用户身份联通），跟 bot8p 跨店学习节奏一致。

### 9.1 关键能力

- 用户 `paper_id` 跨网吧识别（已有 8 圈生态 paper_id 全国唯一）
- 画像云同步：用户在 A 店养的 memory_facts，到 B 店第一次开 MOII 时自动拉取
- 推荐协同：A 店学到的"喜欢辣菜"偏好，在 B 店的 food skill 自动应用
- 隐私边界：用户可选择不漫游（默认 opt-in 退出选项）

### 9.2 实现路径（**跟本架构稿的关系**）

L4.5 = MOII 云端 PoC 通过后的第一个 alpha 能力。具体：
- PoC 阶段（6 月下半月）：3 模拟用户 + 1 模拟跨店事件，验证 paper_id 联通
- alpha（7-8 月）：真实 3-5 家试点店，paper_id 漫游 + 画像同步
- beta（9 月）：30 家店冷启动

---

## 10. **待 user + 唐超讨论的开放问题**

| # | 问题 | 当前推荐 | 决策人 / 截止 |
|---|---|---|---|
| 1 | 共用 codebase 用新仓库 `xiaomo-cloud-platform` 还是 monorepo 子目录 `moii-mvp/cloud-platform/` | 新仓库（解耦边缘端代码） | 邓晖 + 唐超 / 5/22 |
| 2 | 蒸馏 pipeline 技术选型：Airflow / Prefect / 自研 | Prefect（轻量 + Python 原生） | 邓晖 / 5/22 |
| 3 | 能力包格式：YAML / SKILL.md / RAG bundle | SKILL.md（跟 ECC continuous-learning 蓝本一致） | 邓晖 + 唐超 / 5/22 |
| 4 | 联邦学习算法选型：联邦平均 / FedProx / Scaffold | 联邦平均（小样本简单稳） | 邓晖 / 5/22 |
| 5 | 差分隐私 ε 多少 | ε = 1.0（业界推荐起点）/ 后续根据精度 trade-off 调 | 邓晖 + 法务 / 5/29 |
| 6 | 上报频率 | 实时（关键 instinct）+ 每日批量（embedding） | 邓晖 / 5/22 |
| 7 | 数据 lake 技术：PG / S3+Parquet / 双写 | 起步只用 PG（PoC 小数据），alpha 加 S3 | 邓晖 / 5/22 |
| 8 | PoC 用 mock 用户还是真实用户脱敏数据 | mock（避免合规审查阻塞） | 邓晖 / 5/15 |
| 9 | MOII PoC 跟 bot8p PoC **是同一个 PoC 还是两套独立** | **两套独立** — 但共用 shared/ 框架 | 邓晖 + 唐超 / 5/22 |
| 10 | MOII PoC 主开发是邓晖还是新增人手 | **邓晖**（架构 + 实现）+ 唐超 cross review | 邓晖 / 5/22 |

---

## 11. PoC 节奏（**跟 bot8p §4.5.4 同步**）

| 阶段 | 时间 | MOII PoC 内容 | bot8p PoC 内容 | 对照 |
|---|---|---|---|---|
| 准备 | **5/22-5/29** | shared/ 框架设计 / `memory_episodes` schema | shared/ 共建 / `shop_episodes` schema | 共用 framework |
| PoC v0 | **2026-06 下半月** | 3 模拟用户 + S1 闭环蒸馏 | 3 模拟店 + 营销能力包蒸馏 | 各自验证 5 问题 |
| 评审 | **2026-06 月底** | PoC 报告评审 | PoC 报告评审 | 联合 review |
| alpha | **2026-07-08 月** | L4.5 跨网吧漫游 + 真实 3-5 试点用户 | 4 类能力包 + 30 家店冷启动 | conditional on PoC |

---

## 12. 风险与边界

| 风险 | 应对 |
|---|---|
| 用户隐私合规（PIPL Art.28 健康数据） | §6 三道防线 + 健康数据只传 derived embedding |
| 小样本聚合精度不足（< 30 用户） | PoC 用 mock 数据；alpha 找愿意 opt-in 的 30-50 个老用户 |
| 蒸馏精度不达预期（策略包应用没提升 S1 异答相关度） | PoC 评审跌过 → 退回 memory_facts 直接查询 + 1 周回炉 |
| 跟 bot8p PoC 节奏不同步导致 shared/ 框架反复改 | shared/ 框架 5/29 前 freeze，PoC 期间不动 framework，只动 apps/{app}/ |
| L4.5 漫游开通后用户在不同店感受不一致 | 漫游可一键关闭（默认 opt-in 退出选项）|

---

## 13. 不在本架构稿范围

- **完整 alpha / beta 工程化方案**（等 PoC 验证后另写 v1.0）
- **cross-app bridge service**（MOII 云端 ↔ bot8p 云端互通，9 月+ 决定）
- **应用市场 L5**（MOII 方案 §6.3.3 提了，但属于 Q3+ 长期，本稿不覆盖）
- **真实模型微调 / 训练**（本稿只做"蒸馏 prompt"，不微调底座大模型）

---

## 14. 验收（PoC 评审标准，**2026-06 月底**）

- [ ] shared/ 框架可独立部署 + 单测 80%+
- [ ] MOII apps/moii/distill/ 4 类策略蒸馏全跑通（mock 数据）
- [ ] 在 holdout 模拟用户上验证 S1 异答相关度提升 ≥ 10%（基准 = memory_facts 直接查询）
- [ ] 联邦平均算法验证小样本（3-5）稳定性
- [ ] 数据合规法务 review 通过

---

## 15. 版本

| 日期 | 版本 | 变更 | 作者 |
|---|---|---|---|
| 2026-05-14 | v0.1 | 初版 — 跟 bot8p §4.5 对偶 / 架构复用 / PoC 最小闭环 / 10 个开放问题待 review。**待 5/15 跟唐超 + 肖仕华 review** | 邓晖 |
