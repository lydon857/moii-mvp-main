# MOII — 电竞馆智能助手平台

> **MOII**（原名 8claw）— 面向网吧用户与店长的 AI 助手平台
> 业务 PM 肖仕华 · 技术 Tech Lead 邓晖
> GitHub: [Michael00911/moii-mvp](https://github.com/Michael00911/moii-mvp)

---

## 产品鸟瞰

```
                       MOII（原 8claw）
                            │
        ┌───────────────────┼───────────────────┐
        │                   │                   │
   MOII C 端           bot8p（B 端）         接入侧
   网吧上网用户         网吧老板/店长        桌宠 + 实体机器人
   邓晖+陈洪印          唐超主开发           何建峰主+刘万权辅
   5/31 demo            6/15 demo            跟随 MOII demo

                  共用底座：langgraph-server
```

---

## 目录结构

### 核心服务

| 目录 | 说明 |
|---|---|
| `langgraph-server/` | LangGraph 主 backend（MOII C 端 + bot8p 共用底座，intake → router → dispatcher → aggregator → responder） |
| `api-server/` | 业务 API 服务（计费 / 订单 / 菜单 / 会员 / 维护） |

### 数据 / 知识库

| 目录 | 说明 |
|---|---|
| `knowledge-base/` | MOII / bot8p 的 RAG 知识库数据源（lol / valorant / faq / game / menu / operations / troubleshooting / stores 等），含 `scripts/ingest_to_lightrag.py` 数据入库脚本 |

### 接入端 / 客户端

| 目录 | 说明 |
|---|---|
| `robot/` | 桌面机器人固件（Python） |
| `desktop-pet/` | Qt 桌宠（C++ + sherpa-onnx 语音） |
| `chatmoii/` | 桌宠 Web HUD（跟桌宠协同的前端 chat 入口） |
| `moii-user-web/` | MOII C 端官网 |
| `moii-shop-web/` | bot8p 店长端官网 |
| `moii-web/` | 早期 MOII 官网（保留供参考） |

### 基础设施

| 目录 | 说明 |
|---|---|
| `nginx/` | 反向代理（项目启动必需） |
| `ssrf_proxy/` | SSRF 防护代理（项目启动必需） |
| `postgres-init/` | PostgreSQL 初始化 SQL（含 bot8p 审计表等） |

### 运维 / 脚本 / 测试

| 目录 | 说明 |
|---|---|
| `scripts/` | 部署 / 调试 / 数据同步脚本 |
| `tools/` | 工具集 |
| `tests/` | 跨模块测试 + RAG 评估集（`tests/rag_eval/`） |

### 文档

| 目录 | 说明 |
|---|---|
| `docs/` | 项目开发所需的全部文档（方案 / 工作计划 / 日志 / 技术架构 / API / 部署 / 测试） — 详见 **[docs/README.md](docs/README.md)** |

### 历史 / 已废弃（保留供参考）

| 目录 | 说明 |
|---|---|
| `agent-shopkeeper/` | 原 Dify 时代店长 Agent prototype — **已废弃**，被 `langgraph-server/apps/bot8p/` 取代 |
| `chatflow-dsl/` | Dify Chatflow DSL（v1-v5）— **已废弃**，迁 LangGraph 后不再使用 |
| `dify2openai/` | LobeChat 时代协议转换 — **已废弃** |
| `mcp-server/` | MCP gateway prototype — **已废弃** |
| `webapp-conversation/` | Dify WebApp 定制 — Dify 已抛弃，本目录视后续清理 |
| `admin/` | Vue/Vite 管理后台 — 用途待确认（可能 Dify 时代遗留） |

> Dify 时代 4 个遗留模块（agent-shopkeeper / chatflow-dsl / dify2openai / mcp-server）**当前生产不依赖**。清理与否由 owner 评估，见 [docs/journal/decisions/](docs/journal/decisions/)。

### 子项目 / 本地存档（gitignored）

| 目录 | 说明 |
|---|---|
| `dify/` | Dify 源码 submodule — 不入库（自部署需自行 clone） |
| `已交付文档/` | 上游交付文档本地存档（gitignored，标记上游提供的参考资料） |

---

## 文档入口

所有项目开发文档统一在 **[docs/](docs/)**：

```
docs/
├── plans/                 ← 战略方案
│   ├── current/           ← 5/10-5/15 最新版（项目现状分析、MOII/bot8p 平台化方案、AI 底座评估、硬件采购规格、店长端 Agent 清单）
│   └── archive/           ← V2.0 / V3.3 / Agent化转向 / 8圈对接需求（4 月旧版）
├── workplans/             ← 工作计划
│   ├── long-term/         ← 长期规划（实施计划v9 / MOII 版本计划 / 8P 长期规划）+ legacy/（v0.4-v1.0 历史实施计划）
│   ├── 2026-04/           ← W2/W3/W4 邓晖任务规划 + mvp-task-plan
│   ├── 2026-05/           ← 当月 T1-T11 / B1-B13 执行清单（待填）
│   └── references/        ← 陈雪松交付清单等参考资料
├── journal/               ← 日志
│   ├── decisions/         ← 决策纪要（AI 底座选型等）
│   ├── checkpoint/        ← 阶段 checkpoint（w0 报告等）
│   ├── integrations/      ← 集成日志（issue_50 Agent 整合等）
│   └── weekly-snapshots/  ← 每周项目现状快照（待填）
├── architecture/          ← 技术架构
│   ├── memory/ voice/ privacy/ platform/ moii/ rag/    ← 按模块拆
│   ├── decisions/         ← Architecture Decision Records (ADR)
│   └── archive/           ← 老架构探索归档
├── api/                   ← API 接口设计（含 langgraph-integration、desktop-pet、voice 等）
├── ops/                   ← 运维
│   ├── deployment/        ← 部署指南（cloud / mvp / server / RTX3090 配置）
│   └── runbooks/          ← 运维 SOP（#428/#429 待填）
├── testing/               ← 测试报告
├── guides/                ← 各类 guide
│   ├── development/       ← 开发指南（含 MOII 技术栈手册）
│   ├── product-design/    ← 产品设计
│   └── onboarding/        ← 新人入门
└── archive/               ← 历史归档
    ├── exploration/       ← 早期技术探索结论
    └── _backups-legacy/   ← 旧 docs 自动备份
```

最新项目当前状态查看 [项目现状分析 v1.0](docs/plans/current/项目现状分析_v1.0_2026-05-12.md)。

---

## 快速启动

完整本地部署见 **[docs/ops/deployment/mvp-deployment-guide.md](docs/ops/deployment/mvp-deployment-guide.md)**。

```bash
# 启动核心服务
docker compose up -d

# MOII C 端 chat API
curl http://localhost:8100/v1/chat-messages   # langgraph-server (app=moii)

# bot8p 店长端 chat API
curl http://localhost:8200/api/chat           # langgraph-server (app=bot8p)

# 上游业务 API
curl http://localhost:8001/health  # billing
curl http://localhost:8004/health  # memory
```

---

## 状态（2026-05-15）

| 模块 | 状态 |
|---|---|
| MOII C 端核心引擎 | ✅ 5 skills + 路由 + 记忆 + S1 同问异答（PR #111 已合）+ S4 反向训练（PR #121 已合） |
| bot8p 店长端 | 🟡 Phase 3.1 已合（10 skills + 6 tools + 295 行 main），L2-L3 在迭代 |
| 桌宠 (Qt) | 🟡 src/ 完整，分支 3 个迭代中（何建峰） |
| 桌面机器人 | ⚪ 等采购到货（肖仕华对接） |
| 主动推送 | ❌ 0 code（5/31 demo blocker） |
| 灰度发布 + LLM fallback | ❌ #428 待做（5/28） |
| 月底验收 + 压测 | ❌ #429 待做（5/29） |

---

## 角色 / 团队

| 角色 | 人员 | 职责 |
|---|---|---|
| 业务 PM | 肖仕华（`@Michael00911`） | 需求收口 / 跨产品对齐 / 硬件采购 / 跟吴总对接 |
| Tech Lead | 邓晖（`@MouXiaoJun`） | 整体技术架构 / L4 核心系统 / Code Review / 服务器运维 |
| AI / Agent | 陈洪印（`@feiyu9090`） | Agent 配置 / Prompt / RAG 知识库 / 用户记忆 / Code Owner |
| bot8p Owner | 唐超（`@tckeshuichong`） | bot8p 店长端 13 项 P0 经营管理能力 |
| 客户端主力 | 何建峰（`@asd4040`） | 桌宠 + 桌面机器人固件 + 趣上网 APP IM |
| 客户端辅助 | 刘万权（`@lydon857`） | 前端 mock / 桌宠协同 |

---

## 命名说明

- **MOII**（墨一）— 项目品牌名，**取代旧名 "8claw"**
- 本地工作目录仍叫 `8claw/` 是历史遗留，将来可能改名
- GitHub 仓库：`moii-mvp`
