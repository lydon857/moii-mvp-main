# MOII — 架构演进路线图

> **版本:** v1.1 | **日期:** 2026-03-26 | **作者:** 邓晖（Tech Lead）
>
> **⚠️ 2026-04-16 更新**：架构图中 QQ 机器人节点及其关联链路**整体暂缓**（见 memory `project_qq_bot_deferred.md`）。当前活跃入口 = 桌宠 + 管理后台 + 机器人语音（W5+ LiveKit）；升级外发通道推 W5+，W4 走 DB-only (`escalate_events`)。图中 QQ 节点仍保留仅作历史参考。
>
> 本文档定义 MOII 从 MVP 到成熟产品的三阶段架构演进路线。
> 核心理念：**云端管脑（配置管理、数据汇聚），本地跑腿（推理执行、业务对接）。**

---

## 一、终态架构

### 1.1 全局架构

```mermaid
graph TB
    subgraph Cloud["☁️ 云端平台（全国统一，V2 建设）"]
        direction TB
        AC["Agent 配置中心<br/>Chatflow DSL / Prompt / Skill"]
        KC["知识库内容中心<br/>通用游戏库 / 通用 FAQ"]
        API["云端模型 API<br/>DeepSeek fallback"]
        DIST["统一分发通道<br/>版本检查 / 增量下载 / 签名校验"]
        DASH["数据看板<br/>对话日志汇总 / 用户行为分析"]
        ADMIN["平台管理后台<br/>电竞馆接入 / 配置下发 / 灰度发布"]
        DISTILL["模型蒸馏平台（V3）<br/>数据标注 / 小模型微调"]

        AC --> DIST
        KC --> DIST
        ADMIN --> DIST
    end

    subgraph Local["🖥️ 本地节点（每家电竞馆一台服务器）"]
        direction TB
        subgraph Dify["Dify 平台（从云端拉取最新配置）"]
            direction TB
            ROUTER["总路由 Agent<br/>意图识别 → 分发"]
            A1["计费查询 Agent"]
            A2["故障报障 Agent"]
            A3["美食饮品 Agent"]
            A4["游戏推荐 Agent"]
            A5["电竞馆 FAQ Agent"]
            ROUTER --> A1 & A2 & A3 & A4 & A5
        end

        subgraph Model["模型层"]
            DS["Ollama + Qwen2.5-7B（本地主用）"]
            FALLBACK["云端 DeepSeek fallback"]
        end

        subgraph Connector["本地连接器（Adapter）"]
            AD1["8圈 Adapter"] -->|内网直连| SYS1["8圈计费服务器"]
            AD2["无盘 Adapter"] -->|内网直连| SYS2["无盘系统服务器"]
            AD3["菜单 Adapter"] -->|内网直连| SYS3["收银系统"]
        end

        subgraph Infra["基础设施"]
            DOCKER["Docker Compose"]
            DB["PostgreSQL + Weaviate"]
            MONITOR["Uptime Kuma"]
            LOG["日志采集（定时上报）"]
        end

        CONFIG["本店配置 cafe_config.yaml<br/>店名 / 价格 / 套餐 / 本店FAQ / 菜单"]

        A1 --> AD1
        A2 --> AD2
        A3 --> AD3
        A4 -->|RAG 本地检索| DB
        A5 -->|RAG 本地检索| DB
    end

    subgraph User["👤 用户接入"]
        WIDGET["电竞馆桌面 Widget<br/>Dify WebApp 嵌入"]
        QQ["QQ 机器人<br/>go-cqhttp / NapCat"]
    end

    DIST -->|"配置下发 (HTTPS Pull)"| Dify
    LOG -->|"日志上报 (HTTPS Push)"| DASH
    Dify --> Model
    API -.->|fallback 调用| DS
    User --> Dify

    style Cloud fill:#e8f4fd,stroke:#2196F3
    style Local fill:#f3e8fd,stroke:#9C27B0
    style User fill:#e8fde8,stroke:#4CAF50
    style Dify fill:#fff3e0,stroke:#FF9800
```

### 1.2 配置分发与日志上报

```mermaid
sequenceDiagram
    participant C as ☁️ 云端配置中心
    participant L as 🖥️ 本地同步 Agent
    participant D as Dify 平台
    participant W as Weaviate 向量库

    Note over L: 每 5 分钟执行一次
    L->>C: GET /api/sync/manifest
    C-->>L: {version: "5.1.0", checksum: "abc123"}

    alt 版本有更新
        L->>C: GET /api/sync/download/dsl/v5.1.0
        C-->>L: MOII-chatflow.yml
        L->>C: GET /api/sync/download/knowledge/game-kb-v3.json
        C-->>L: 知识库文档
        L->>L: 校验签名
        L->>D: 调用 Dify API 导入 DSL
        L->>D: 调用 Dify API 更新知识库文档
        D->>W: 重新向量化索引
        L->>L: 写入本地版本记录
    else 版本无变化
        L->>L: 跳过，等待下次检查
    end

    Note over L: 每小时执行一次
    L->>D: 调用 Dify API 导出对话日志
    L->>L: 脱敏处理（卡号遮蔽）
    L->>C: POST /api/logs/upload
```

---

## 二、分阶段演进

### 2.1 阶段总览

```mermaid
timeline
    title MOII 架构演进时间线
    section MVP（4月）
        本地独立运行 : Dify + Ollama Qwen2.5-7B
                     : Adapter × 3（Mock → 真实）
                     : RAG 知识库（本地）
                     : Widget + QQ 机器人
                     : 5 家店跑通
    section V2（5-6月）
        云端管控平台   : Agent 配置中心
                      : 知识库内容分发
                      : 数据看板（Metabase）
                      : 平台管理后台
                      : 多店统一管理
    section V3（下半年）
        智能优化       : 模型蒸馏平台
                      : A/B 测试框架
                      : 自动 Prompt 优化
                      : 多租户 SaaS
                      : 店长版 AI 助手
```

### 2.2 MVP 阶段（4 月，当前）

**目标：** 5 家电竞馆独立运行，验证场景价值。

**范围：**

| 模块 | 状态 | 说明 |
|------|------|------|
| Dify 平台 + Chatflow v5 | ✅ 已验证 | Ollama + Qwen2.5-7B 本地主用 + 云端 DeepSeek fallback，5 路意图分类 |
| 3 个 Adapter（计费/运维/菜单） | ✅ Mock 就绪 | W1 对接真实 API |
| 2 个 RAG 知识库（游戏/FAQ） | ✅ 已导入 | 演示数据，W2 替换真实内容 |
| cafe_config.yaml | 待开发 | W3 任务，多店差异化 |
| Docker Compose 一键部署 | ✅ 已配置 | W3 出部署包 |
| 桌面 Widget（Dify WebApp） | 待开发 | W2 任务 |
| QQ 机器人 | 待开发 | W2 任务 |

**不做的：** 云端配置中心、数据看板、管理后台、模型蒸馏、多店统一管理。每家店独立部署、独立配置。

**MVP 架构简图：**

```mermaid
graph LR
    subgraph Cafe["电竞馆服务器（独立部署）"]
        D["Dify + Ollama Qwen2.5-7B<br/>+ 云端 DeepSeek fallback"]
        AD["Adapter × 3"]
        KB["RAG 知识库<br/>本地 Weaviate"]
        CF["cafe_config.yaml"]
        DC["Docker Compose"]
    end

    U1["桌面 Widget"] --> D
    U2["QQ 机器人"] --> D
    D --> AD
    D --> KB
    AD -->|内网| B1["8圈"]
    AD -->|内网| B2["无盘"]
    AD -->|内网| B3["收银"]

    style Cafe fill:#fff3e0,stroke:#FF9800
```

> 每家店独立一套，手动部署和更新。

---

### 2.3 V2 阶段（5–6 月）

**目标：** 云端统一管控，告别逐店手动运维。

**新增模块：**

#### 云端配置中心

统一管理所有 Agent 配置，本地节点自动同步。

```mermaid
graph TB
    subgraph ConfigCenter["云端配置中心"]
        DSL["Chatflow DSL 版本管理<br/>v5.1.0 (生产) / v5.2.0-beta (灰度) / v5.0.9 (可回滚)"]
        PROMPT["Prompt 模板管理<br/>计费 / 运维 / 点单 / 游戏 / FAQ"]
        SKILL["Skill 配置<br/>operationId 映射 / 意图关键词"]
    end

    subgraph Repo["配置仓库（Git / 对象存储）"]
        F1["/dsl/v5.1.0/MOII-chatflow.yml"]
        F2["/prompts/v5.1.0/*.txt"]
        F3["/knowledge/game-kb-v3.json"]
        F4["/knowledge/faq-common-v2.json"]
        F5["/manifest.json<br/>版本号 + 校验和"]
    end

    subgraph API["分发 API"]
        A1["GET /api/sync/manifest"]
        A2["GET /api/sync/download/{path}"]
    end

    ConfigCenter --> Repo --> API

    style ConfigCenter fill:#e3f2fd,stroke:#1976D2
```

**实现路线：**
- 最简方案（零开发）：云端用 Git 仓库，本地 cron + `git pull` + Dify API 导入脚本
- 正式方案：开发一个轻量分发服务，支持灰度发布、版本回滚、签名校验

#### 知识库内容中心

与配置中心共用同一套分发通道。内容在云端编辑维护，检索在本地 Weaviate 执行。

```mermaid
graph TB
    subgraph CloudKB["☁️ 通用层（云端管理，全国统一）"]
        G["游戏推荐库<br/>热门游戏 / 配置需求 / 评分"]
        F["通用 FAQ<br/>电竞馆行业通用问答"]
    end

    subgraph LocalKB["🖥️ 本店层（本地管理，各店独立）"]
        LF["本店 FAQ<br/>价格 / 套餐 / 营业时间 / WiFi"]
        LM["本店菜单<br/>商品列表（静态数据）"]
    end

    subgraph DifyKB["Dify 知识库（本地 Weaviate）"]
        KB1["[通用] 游戏推荐 KB"]
        KB2["[通用] FAQ 通用 KB"]
        KB3["[本店] FAQ 本店 KB"]
        KB4["[本店] 菜单 KB"]
    end

    CloudKB -->|云端同步| KB1 & KB2
    LocalKB -->|cafe_config 生成| KB3 & KB4

    A4["游戏推荐 Agent"] -->|检索| KB1
    A5["FAQ Agent"] -->|同时检索| KB2 & KB3

    style CloudKB fill:#e3f2fd,stroke:#1976D2
    style LocalKB fill:#f3e8fd,stroke:#9C27B0
    style DifyKB fill:#fff3e0,stroke:#FF9800
```

> Dify 的知识库检索节点支持同时检索多个数据集，本店内容自动覆盖通用内容中的同类问题。

#### 数据看板

各店 Dify 对话日志定时上报，云端汇聚分析：

```mermaid
graph LR
    subgraph Cafes["各电竞馆本地节点"]
        CA["A店 日志采集"]
        CB["B店 日志采集"]
        CC["C店 日志采集"]
    end

    subgraph Pipeline["上报流程"]
        P1["Dify API 导出对话记录"]
        P2["脱敏处理（卡号遮蔽）"]
        P3["POST /api/logs/upload"]
    end

    subgraph Dashboard["☁️ 云端看板（Metabase / Grafana）"]
        D1["日活对话数（按店/天）"]
        D2["Skill 使用分布"]
        D3["意图分类准确率"]
        D4["平均响应时间"]
        D5["异常率监控"]
        D6["月度趋势报告"]
    end

    CA & CB & CC --> P1 --> P2 --> P3 --> Dashboard

    style Dashboard fill:#e8f5e9,stroke:#4CAF50
```

#### 平台管理后台

Web 管理界面，运营人员使用：

| 功能 | 说明 | 优先级 |
|------|------|--------|
| 电竞馆列表管理 | 增删改查、在线状态 | P0 |
| 配置版本发布 | 选择版本 → 选择目标店 → 发布 | P0 |
| 知识库内容编辑 | 在线编辑游戏库 / FAQ | P1 |
| 数据看板查看 | 嵌入 Metabase 报表 | P1 |
| 灰度发布 | 先发 1 家 → 观察 → 全量 | P2 |
| 版本回滚 | 一键回退到上一版本 | P2 |

---

### 2.4 V3 阶段（下半年）

**目标：** 数据驱动的智能优化，向 SaaS 产品演进。

#### 模型蒸馏平台

利用生产环境积累的对话数据，优化模型效果：

```mermaid
graph LR
    A["用户对话"] --> B["日志汇聚"]
    B --> C["数据标注"]
    C --> D["微调训练<br/>Qwen2.5-7B LoRA"]
    D --> E["效果评估"]
    E --> F["灰度部署"]
    F --> G["效果提升"]
    G -->|数据飞轮| A

    style D fill:#ffecb3,stroke:#FFA000
```

| 步骤 | 说明 | 前提条件 |
|------|------|---------|
| 数据积累 | 收集 10 万+ 轮对话数据 | V2 日志上报稳定运行 3 个月 |
| 数据标注 | 标注意图分类准确性、回复质量 | 人工 + Claude 辅助标注 |
| 模型微调 | 基于 Qwen2.5-7B 做 LoRA 微调 | 需 GPU 服务器（云端） |
| 效果评估 | 在测试集上对比微调前后 | 自动化评测脚本 |
| 灰度部署 | 1 家店先用微调模型 | V2 灰度发布能力 |
| 全量推广 | 效果确认后全国推送 | — |

> **MVP/V2 阶段不投入任何蒸馏资源。** 先用 Ollama + Qwen2.5-7B 本地推理跑通业务，积累数据，V3 再考虑。

#### 其他 V3 能力

| 能力 | 说明 |
|------|------|
| A/B 测试框架 | 同一 Skill 的不同 Prompt 版本对比效果 |
| 自动 Prompt 优化 | 基于用户反馈自动调整 Prompt |
| 多租户 SaaS | 不同电竞馆品牌独立管理后台 |
| 自定义 Skill 市场 | 电竞馆可自定义 / 安装第三方 Skill |
| 店长版 | 独立的店长管理 AI 助手（V2.0 方案书已提及） |

---

## 三、关键设计决策

### 3.1 云端不参与实时推理链路

```mermaid
graph LR
    subgraph Correct["✅ 正确：云端只做管理面"]
        U1["用户提问"] --> D1["本地 Dify"]
        D1 --> DS1["Ollama Qwen2.5-7B(本地)"]
        D1 --> AD1["本地 Adapter"]
        AD1 --> SYS1["8圈/无盘(内网)"]
        DS1 --> D1
        D1 --> R1["回复用户"]
    end

    style Correct fill:#e8f5e9,stroke:#4CAF50
```

```mermaid
graph LR
    subgraph Wrong["❌ 错误：云端参与实时链路"]
        U2["用户提问"] --> D2["本地 Dify"]
        D2 -->|多一跳| CL["云端平台"]
        CL --> DS2["模型 API"]
        CL --> AD2["云端 Adapter"]
        AD2 -->|无法直连| SYS2["8圈(内网) ❌"]
    end

    style Wrong fill:#ffebee,stroke:#f44336
```

云端平台只做管理面（配置分发、日志汇聚），不做数据面（实时对话）。原因：

1. **延迟：** 多一跳 = 多 100–300ms，影响用户体验
2. **可用性：** 云端平台挂了不影响本地对话
3. **隔离：** 8 圈/无盘在内网，只有本地能直连
4. **成本：** 不需要云端处理实时流量

### 3.2 知识库在本地检索，内容从云端同步

```mermaid
graph LR
    subgraph Cloud["☁️ 云端"]
        EDIT["运营编辑内容"] --> EXPORT["导出为文档"]
    end

    subgraph Local["🖥️ 本地"]
        IMPORT["接收文档"] --> DIFY["导入 Dify 知识库"]
        DIFY --> WV["Weaviate 索引"]
        WV --> SEARCH["本地向量检索<br/>延迟 < 100ms"]
    end

    EXPORT -->|分发通道| IMPORT

    style Cloud fill:#e3f2fd,stroke:#1976D2
    style Local fill:#f3e8fd,stroke:#9C27B0
```

好处：检索延迟 < 100ms（本地向量数据库）；断网时知识库仍可用；运营人员在云端统一编辑，不需要登录每家店的 Dify。

### 3.3 配置分发采用 Pull 模式

```mermaid
graph TB
    subgraph Pull["✅ Pull 模式（推荐）"]
        direction LR
        L1["本地定时拉取"] --> L2["检查版本号"] --> L3["有更新则下载"]
    end

    subgraph Push["⚠️ Push 模式（不采用）"]
        direction LR
        P1["云端主动推送"] --> P2["每个节点"]
    end

    style Pull fill:#e8f5e9,stroke:#4CAF50
    style Push fill:#fff3e0,stroke:#FF9800
```

Pull 优势：本地节点主动控制更新时机（可在低峰期更新），网络断开时不会丢失推送，无需维护长连接，新节点上线自动获取最新版本。

### 3.4 本店数据与通用数据分层

```mermaid
graph TB
    subgraph Common["通用层（云端管理，全国一致）"]
        C1["游戏推荐库"]
        C2["行业通用 FAQ"]
        C3["Agent Prompt 模板"]
    end

    subgraph Store["本店层（本地管理，各店独立）"]
        S1["本店价格 / 套餐"]
        S2["本店菜单"]
        S3["本店 FAQ（WiFi密码等）"]
        S4["本店品牌素材"]
    end

    QUERY["用户: 包夜多少钱?"] --> Store
    Store -->|优先匹配| RESULT["返回本店价格 ¥30"]
    Store -.->|未匹配时| Common
    Common -.-> RESULT2["返回通用回答"]

    style Common fill:#e3f2fd,stroke:#1976D2
    style Store fill:#f3e8fd,stroke:#9C27B0
```

优先级：**本店数据 > 通用数据**（用户问"包夜多少钱"，优先返回本店价格）。

---

## 四、技术栈演进

| 层 | MVP（4月） | V2（5–6月） | V3（下半年） |
|----|-----------|------------|-------------|
| Agent 平台 | Dify (Chatflow) | Dify + LangGraph（复杂场景） | LangGraph 为主 |
| 大模型 | Ollama + Qwen2.5-7B 本地主用 + 云端 DeepSeek fallback | + Qwen-Plus | + 蒸馏小模型 |
| 用户前端 | Dify WebApp (webapp-conversation) | 定制 WebApp | 自研前端 |
| 配置管理 | 手动部署 DSL | Git + 同步脚本 | 配置中心服务 |
| 知识库 | 手动上传 Dify | 云端编辑 + 自动同步 | + 自动扩充 |
| 数据分析 | Dify 内置日志 | Metabase 看板 | + BI 报表 |
| 部署方式 | 每店 Docker Compose | 统一部署脚本 + 远程管理 | Kubernetes（可选） |
| 监控 | Uptime Kuma | + 日志采集上报 | Prometheus + Grafana |

---

## 五、风险与决策点

### MVP → V2 的前提条件

| 条件 | 说明 |
|------|------|
| MVP 5 家店稳定运行 2 周+ | 证明本地架构可行 |
| 日均对话量 > 100 次/店 | 证明有用户价值 |
| 运营团队反馈需要统一管理 | 证明管控平台有需求 |
| 开发资源可用 | V2 需要额外开发配置中心和看板 |

### 需要团队讨论的决策项

| 决策项 | 选项 | 影响 | 建议时间 |
|--------|------|------|---------|
| V2 配置中心用 Git 还是自研 | Git 零开发 / 自研更灵活 | V2 工作量 | W3 讨论 |
| V2 数据看板用 Metabase 还是自研 | Metabase 快 / 自研定制 | V2 工作量 | W3 讨论 |
| V2 是否升级 LangGraph 为主力 | 更灵活 / 增加复杂度 | 架构变化 | V2 启动前 |
| V3 蒸馏是否自建还是外包 | 自建需算法能力 / 外包可控 | 团队扩充 | V2 末期 |
