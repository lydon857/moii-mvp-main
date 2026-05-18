# 平台管理侧架构规划

> **版本**: v1 | **日期**: 2026-04-17 | **作者**: 邓晖
> **状态**: 初稿，待团队评审
> **前置文档**: `architecture-roadmap.md`（v1.1, 2026-03-26, 核心原则可信；技术栈已演进需刷新）

---

## 一、背景与现状

### 1.1 产品结构

每个场所（电竞馆）部署两个产品：

```
场所 A（电竞馆）
  +-- MOII（墨一）     面向消费者：桌宠 AI 客服 / 故障引导 / 语音交互
  +-- 8P 机器人        面向店长/网管：经营数据 / AI 助手 / 运维管理
```

平台总控（云端）统管所有场所的 MOII + 8P 部署。

### 1.2 可信基线

| 类别 | 可信 | 不可信（需重做） |
|------|------|----------------|
| **后端核心** | langgraph-server（router / skills / memory / voice-proxy / db_pool） | agent-shopkeeper（8P 后端） |
| **前端** | 无 | /admin（React 代码全部不可信） |
| **协议** | architecture-roadmap.md 核心原则 | platform_sync/ HMAC 实现（仅讨论级） |
| **文档** | W4 规划 / voice_proxy_design / stt_tts 决策 / architecture-roadmap 原则层 | roadmap 技术栈细节（Dify 已被替代） |

### 1.3 核心原则（沿用 architecture-roadmap）

1. **云端管脑，本地跑腿** -- 平台只做管理面（配置/数据/运维），不参与实时推理链路
2. **配置同步用 Pull** -- 场所主动拉取，断网不丢推送，低峰期更新
3. **本店数据 > 通用数据** -- 用户问题优先匹配本店数据
4. **场所独立可用** -- 平台挂了不影响场所正常运行

### 1.4 技术栈演进对照（roadmap v1.1 -> 当前实际）

| 层 | roadmap 写的 | 当前实际 |
|---|---|---|
| Agent 平台 | Dify Chatflow | **langgraph-server**（已全面替代 Dify） |
| 用户前端 | Dify WebApp | **Qt 桌宠**（QWebEngineView + QWebChannel） |
| 大模型 | Ollama + Qwen2.5-7B | 同，+ DeepSeek fallback |
| 知识库 | Dify + Weaviate | **langgraph-server skills/ + knowledge-base/**（Markdown/YAML） |
| 语音 | 无 | **voice-proxy**（Edge-TTS + Whisper STT） |
| 故障引导 | 无 | **guidance FSM + action_script**（W4 新增） |
| 升级事件 | 无 | **escalate_events 表**（W4 新增） |
| 记忆系统 | 无 | **三层记忆**（facts / profiles / log） |
| 数据库 | PostgreSQL + Weaviate | **PostgreSQL**（asyncpg, db_pool.py） |
| 部署 | Docker Compose | 同 |

---

## 二、三层架构

```
+----------------------------------------------------------+
|                    平台总控（云端）                         |
|  +------------+  +----------+  +--------+  +-----------+  |
|  | 场所管理    |  | 配置中心  |  | 数据看板 |  | 账户/权限  |  |
|  +------------+  +----------+  +--------+  +-----------+  |
|  +------------+  +----------+  +--------+                 |
|  | 知识库管理  |  | 升级事件  |  | 版本发布 |                 |
|  +------------+  +----------+  +--------+                 |
+-----------------------------+----------------------------+
                              | HTTPS Pull + Push 上报
                              v
+----------------------------------------------------------+
|                   场所节点（每店一台）                       |
|  +-------------------------+  +------------------------+  |
|  |       MOII（墨一）       |  |     8P 机器人           |  |
|  |  langgraph-server       |  |  8p-server（新建）      |  |
|  |  - router/skills/FSM    |  |  - 经营查询 Agent       |  |
|  |  - voice-proxy          |  |  - 交班/报表            |  |
|  |  - guidance/action_script|  |  - 设备监控             |  |
|  |  - memory system        |  |  - 网管工具             |  |
|  +-------------------------+  +------------------------+  |
|  +-----------------------------------------------------+  |
|  |                 共享基础设施                           |  |
|  |  PostgreSQL | Redis | Ollama | Docker Compose        |  |
|  +-----------------------------------------------------+  |
+----------------------------------------------------------+
```

### 2.1 MOII 与 8P 的关系

| 维度 | MOII（墨一） | 8P 机器人 |
|------|------------|----------|
| **面向** | 消费者（网吧用户） | 店长 / 网管 |
| **入口** | 桌宠（Qt 桌面端） | 店长管理端（Web / 移动端 待定） |
| **核心功能** | 计费查询 / 故障引导 / 游戏推荐 / 点餐 / FAQ / 语音 | 经营数据查询 / 交班报告 / 设备巡检 / AI 运营助手 |
| **后端** | langgraph-server（已有，可信） | 同一代码库，独立进程 8p-server（product=8p） |
| **数据库** | 共用 PostgreSQL | 共用 PostgreSQL |
| **LLM** | 共用 Ollama + DeepSeek | 共用 Ollama + DeepSeek |
| **与平台通信** | sync-agent 统一上报/拉取 | 同 |

**关键决策：MOII 和 8P 共架构、共代码库，编排为两个独立进程部署**。理由：
- 一套 Agent 框架（router/planner/executor/memory/LLM/db_pool）不重复维护
- 通过 `product=moii|8p` 标识加载不同的 skills/tools/prompts
- 两个独立进程 = 独立端口、独立容器、故障隔离、可独立升级
- 共享 Ollama/DB/Redis 实例，通过前缀/视图/优先级隔离

**共享资源隔离规则（四方审阅 2026-04-17 补）**：

| 共享资源 | 隔离措施 | 理由 |
|----------|---------|------|
| **PostgreSQL** | 8P **只通过只读视图（view）读取 MOII 表**，不直接读原表 | MOII migrate 改表时只需维护视图兼容，不打断 8P；视图 = 契约层 |
| **Redis** | 强制 key 前缀 `moii:` / `8p:`，或使用不同 DB 号（MOII=0, 8P=1） | 防止 key 同名互踩；一个 FLUSHDB 不影响另一个 |
| **Ollama** | MOII 请求优先级高于 8P；8P 长上下文请求（交班报告）加队列排队 | 防止 8P 大查询阻塞 MOII 面客实时响应 |

**schema 演进兼容契约**：
- MOII 每次 migration 必须同步维护 8P 可读的视图（`v_escalate_events` / `v_unresolved_questions` / `v_memory_profiles`）
- 视图遵循 N-1 兼容：新版本视图保留旧字段（可 NULL），新增字段对旧版本 8P 不可见
- 两个产品发版时差期间（一半新一半旧）必须通过视图兼容保证不出错

### 2.2 平台总控模块

| 模块 | 功能 | 数据来源 | 优先级 |
|------|------|---------|--------|
| **场所管理** | 场所列表 / 在线状态 / 基础信息 / 上下线 | 场所注册 + 心跳 | P0 |
| **配置中心** | Agent 配置 / Skill 模板 / Prompt 版本管理 / 灰度发布 | Git 仓库或对象存储 | P0 |
| **知识库管理** | 通用知识库编辑 / 故障 YAML 管理 / FAQ 维护 | 平台 DB + 分发 | P0 |
| **数据看板** | 对话量 / 故障解决率 / 升级率 / 响应时长 / 按店对比 | 场所定时上报 | P1 |
| **升级事件总览** | 跨店 escalate_events 汇总 / 处置状态跟踪 / 趋势 | 场所上报 | P1 |
| **账户权限** | 内部运营账号 / 场所管理员账号 / RBAC（预留代理商） | 平台 DB | P1 |
| **版本发布** | MOII / 8P 版本管理 / 升级包分发 / 灰度 / 回滚 | 构建产物存储 | P2 |
| **设备监控** | 各场所机位在线率 / 桌宠状态 / 异常告警 | 场所上报 | P2 |

---

## 三、场所侧 -- MOII 已有能力盘点

以下是 langgraph-server 当前可信的、平台可直接对接的能力：

| 能力 | 端点/模块 | 状态 | 平台可对接方式 |
|------|----------|------|--------------|
| AI 对话 | `POST /v1/chat-messages` | 已上线 | 对话日志上报 |
| 未解决问题 | `GET /admin/unresolved` | 已上线 | 定时拉取汇总 |
| 运行指标 | `GET /admin/metrics` | 已上线 | 定时采集 |
| 语音 TTS | `POST /v1/audio/synthesize` | 已上线 | 配置同步（voice/rate） |
| 语音 STT | `POST /v1/audio/transcribe` | W4 Whisper | 配置同步（model/provider） |
| 记忆系统 | db_pool.py 三表 | 已上线 | 画像汇总上报 |
| 故障引导 | guidance FSM + /v1/room/* | W4 进行中 | session 日志上报 |
| 升级事件 | escalate_events 表 | W4 进行中 | 事件上报 |
| 知识库 | skills/ + knowledge-base/ | 已上线 | 配置下发覆盖 |
| Feature Flag | GUIDANCE_ENABLED 等 | W4 进行中 | 配置下发控制 |

---

## 四、场所侧 -- 8P 店长 Agent（共架构，独立进程）

### 4.1 设计原则

8P 店长端**本质是一个 Agent**，不是传统 CRUD 后台。店长通过自然语言对话驱动：

```
店长: "今天营收多少"        -> Agent 调 tool 查 8圈 API -> 返回数据
店长: "把包厢最低消费改成88" -> Agent 调 tool 改配置 -> 返回确认
店长: "生成交班报告"        -> Agent 聚合多数据源 -> 输出报告
店长: "3号机位怎么离线了"    -> Agent 查设备状态 -> 返回诊断
```

**与 MOII 的关系：langgraph-server 内部 core + apps 共架构，编排为两个独立容器。**

### 4.2 langgraph-server 内部架构（core + apps）

#### 4.2.1 目录结构

```
8claw/
  |-- langgraph-server/                          # 统一项目目录
  |     |
  |     |-- core/                                # 公共框架层（app 无关）
  |     |     |-- __init__.py
  |     |     |-- llm.py                         # LLM 客户端（Ollama/DeepSeek 双通道 + 熔断）
  |     |     |-- circuit_breaker.py             # 熔断器
  |     |     |-- db_pool.py                     # 连接池
  |     |     |-- redis_client.py                # Redis 客户端
  |     |     |-- config.py                      # 基础配置（DB/Redis/LLM/Server 通用参数）
  |     |     |-- state.py                       # Agent 状态定义
  |     |     |-- middleware.py                  # 通用中间件（CORS/日志/鉴权骨架）
  |     |     |-- request_id.py                 # 请求追踪
  |     |     |-- tracing.py                    # 链路追踪
  |     |     |-- cost_tracker.py               # 成本追踪
  |     |     |-- guardrail.py                  # 安全护栏
  |     |
  |     |-- engine/                              # Agent 引擎层（app 无关）
  |     |     |-- __init__.py
  |     |     |-- graph.py                       # LangGraph 图定义（通用骨架）
  |     |     |-- router.py                      # 意图路由（加载不同 app 的 prompt）
  |     |     |-- planner.py                     # 多步规划
  |     |     |-- executor.py                    # 工具执行器
  |     |     |-- dispatcher.py                  # 分发
  |     |     |-- aggregator.py                  # 聚合
  |     |     |-- responder.py                   # 回复生成
  |     |     |-- intake.py                      # 输入预处理
  |     |     |-- tool_registry.py               # 工具注册表（按 app 过滤）
  |     |     |-- skill_loader.py                # Skill 加载器（按 app 目录加载）
  |     |
  |     |-- providers/                           # 外部服务提供方（app 无关）
  |     |     |-- base.py
  |     |     |-- stt_whisper.py / stt_aliyun.py / stt_tencent.py
  |     |     |-- tts_edge.py / tts_aliyun.py
  |     |
  |     |-- memory/                              # 记忆系统（app 无关）
  |     |     |-- memory_writer.py
  |     |     |-- memory_keys.py
  |     |     |-- profile_generator.py
  |     |
  |     |-- apps/                                # 各 app（每个 app = 一个独立 server）
  |     |     |
  |     |     |-- moii/                          # langgraph-moii（APP=moii, :8100）
  |     |     |     |-- __init__.py
  |     |     |     |-- config.py                # MOII 专属配置（PERSONA_NAME="小八"等）
  |     |     |     |-- main.py                  # FastAPI app 入口, port 8100
  |     |     |     |-- api_routing.py           # MOII API 路由注册
  |     |     |     |-- mcp_server.py            # MCP 节点（取代独立 mcp-server）
  |     |     |     |-- prompts/                 # MOII 系统 prompt / router prompt
  |     |     |     |-- skills/                  # MOII 技能 YAML
  |     |     |     |-- tools/                   # MOII 工具（billing/fault/food/rag...）
  |     |     |     |-- services/                # MOII 业务服务（voice 等）
  |     |     |
  |     |     |-- bot8p/                         # langgraph-bot8p（APP=bot8p, :8200）
  |     |           |-- __init__.py
  |     |           |-- config.py                # 8P 专属配置（PERSONA_NAME="八哥"等）
  |     |           |-- main.py                  # FastAPI app 入口, port 8200
  |     |           |-- api_routing.py           # 8P API 路由注册
  |     |           |-- mcp_server.py            # MCP 节点
  |     |           |-- prompts/                 # 8P 系统 prompt / router prompt
  |     |           |-- skills/                  # 8P 技能 YAML
  |     |           |-- tools/                   # 8P 工具（revenue/device/shop_config...）
  |     |           |     |-- adapters/          # 第三方系统适配层（8圈/无盘/收银）
  |     |           |-- services/                # 8P 业务服务
  |     |
  |     |-- Dockerfile                           # 单一镜像，APP 环境变量决定入口
  |     |-- requirements.txt                     # 统一依赖
  |     |-- tests/                               # 测试（按 app 子目录组织）
```

**关键特征**：
- **一个 langgraph-server 目录**，内部 core/ + engine/ + providers/ + memory/ 是公共层，apps/ 下放各产品
- **一份 Dockerfile、一个镜像**（`moii/langgraph-server:latest`），通过 `APP=moii|bot8p` 环境变量决定启动哪个 app
- 两个 app 共享同一份 requirements.txt（公共依赖 + 各 app 特有依赖合并）
- import 路径清晰：`from core.db_pool import ...`、`from engine.router import ...`
- **MCP 能力内聚**：每个 app 自带 `mcp_server.py`，不再独立部署 mcp-server 服务

#### 4.2.2 Docker 编排

```yaml
# docker-compose.yaml（实际实现）

langgraph-moii:                            # MOII 面客 Agent
  image: moii/langgraph-server:latest      # 同一镜像
  build:
    context: ./langgraph-server
  container_name: moii-langgraph-moii
  environment:
    APP: moii
    SERVER_PORT: 8100
  ports: ["8100:8100"]
  depends_on: [db_postgres, redis]

langgraph-bot8p:                           # 8P 店长 Agent
  image: moii/langgraph-server:latest      # 同一镜像
  build:
    context: ./langgraph-server
  container_name: moii-langgraph-bot8p
  environment:
    APP: bot8p
    SERVER_PORT: 8200
  ports: ["8200:8200"]
  depends_on: [db_postgres, redis]
```

`Dockerfile` 启动命令（节选）：

```dockerfile
ENV APP=moii
EXPOSE 8100 8200
CMD ["sh", "-c", "uvicorn apps.${APP}.main:app --host 0.0.0.0 --port ${SERVER_PORT}"]
```

**一次构建、一个镜像、两个容器**，site-agent 管理两个容器实例，可独立重启。

#### 4.2.3 公共层 vs App 层划分标准

| 归属 | 判断标准 | 举例 |
|------|---------|------|
| **core/** | 不含业务语义，纯基础设施 | db_pool, redis, llm, config, middleware |
| **engine/** | Agent 执行流程，不依赖具体 skill/tool | router, planner, executor, graph |
| **providers/** | 外部服务适配，app 无关 | STT/TTS provider |
| **memory/** | 记忆读写框架，app 无关 | memory_writer, profile_generator |
| **apps/X/** | 含业务语义，某个产品独有 | MOII 的 billing tool, 8P 的 revenue tool |

**边界规则**：
- apps/ 下的代码可以 import core/、engine/、providers/、memory/
- core/ 和 engine/ **不能** import apps/ 下的任何东西（依赖方向单向）
- apps/moii/ 和 apps/8plusbot/ **不能** 互相 import

#### 4.2.4 工具注册机制

```python
# engine/tool_registry.py
class ToolRegistry:
    _tools: dict[str, dict[str, Tool]] = {}   # {app: {tool_name: Tool}}

    @classmethod
    def register(cls, app: str, name: str, tool: Tool):
        cls._tools.setdefault(app, {})[name] = tool

    @classmethod
    def get_tools(cls, app: str) -> dict[str, Tool]:
        return cls._tools.get(app, {})

# apps/moii/tools/billing.py
from engine.tool_registry import ToolRegistry

@ToolRegistry.register("moii", "query_billing")
def query_billing(...): ...

# apps/8plusbot/tools/revenue.py
from engine.tool_registry import ToolRegistry

@ToolRegistry.register("8plusbot", "query_revenue")
def query_revenue(...): ...
```

Router 在做意图识别时，只看当前 app 注册的 tools/skills，互不可见。

### 4.3 8P Agent 功能规划

> **2026-04-21 定调**：店长端只做两件核心事 —— ①**改店铺设置**、②**查报表/营收**。
> 其他功能（设备/库存/未解决问题/网管）是支撑性补充，不是主线。

**核心能力（Phase 3 P0，必须有）**：

| 功能 | 对话示例 | 工具调用 | 数据源 |
|------|---------|---------|--------|
| **① 修改店铺设置** | "把包厢最低消费改成88""A区改为20元/小时""夜场时段改成22-8点" | update_shop_config | 8圈配置 API（内网，二次确认 + 审计） |
| **② 查询营收/报表** | "今天营收多少""上座率多少""生成交班报告""昨天夜班报告" | query_revenue / generate_shift_report | 8圈计费 API + escalate_events |

**补充能力（Phase 3+ P1，按需）**：

| 功能 | 对话示例 | 工具调用 | 数据源 |
|------|---------|---------|--------|
| 升级事件处置 | "有什么未处理的升级事件""标记已解决" | query_escalate / resolve_escalate | PG 视图 v_escalate_events |
| 设备状态 | "3号机位怎么离线了""哪些机器超过3天没人用" | query_devices | 无盘系统 API（内网） |
| 库存查询 | "可乐还有多少""今日销量Top5" | query_inventory | 收银系统 API（内网） |
| 未解决问题 | "最近用户问了什么我们答不上来的" | query_unresolved | PG 视图 v_unresolved_questions |

**后续能力（Phase 4+ P2）**：

| 功能 | 对话示例 | 工具调用 | 数据源 |
|------|---------|---------|--------|
| 网管工具 | "重启3号机""清理A区缓存" | restart_device / clear_cache | MCP 远程操作 |

### 4.4 8P 专属技术选型

#### 4.4.1 Agent 人设

| 项 | MOII（对比） | 8P |
|----|------------|-----|
| **人设名** | 小八（活泼、面向消费者） | 八哥（专业、面向店长） |
| **语气** | 可爱、口语化、有表情 | 简洁、数据导向、直接给结论 |
| **回复风格** | 引导式、可追问 | 结论先行 + 数据支撑，不啰嗦 |
| **prompt 侧重** | 服务引导、情绪安抚 | 数据准确性、操作确认、风险提示 |

#### 4.4.2 Router 策略

8P 的意图空间比 MOII 小且聚焦，router prompt 需要单独设计：

```
8P 意图分类：
1. revenue_query    -- 经营数据（营收/上座率/客流/会员）
2. shift_report     -- 交班报告（生成/查询历史）
3. escalate_manage  -- 升级事件（查看/标记/统计）
4. config_modify    -- 配置修改（价格/区域/时段）-- 需二次确认
5. device_status    -- 设备状态（在线率/离线诊断/巡检）
6. inventory_query  -- 库存/菜单/销量
7. device_operate   -- 网管操作（重启/清理）-- 需二次确认
8. chitchat         -- 闲聊/帮助/使用说明
```

**危险操作保护**：`config_modify` 和 `device_operate` 类意图必须走**二次确认流程**：
- Agent 先回复操作预览（"将把 A 区价格从 15 元/小时改为 20 元/小时，确认？"）
- 店长确认后才执行
- 关键操作写入审计日志（who/when/what/old_value/new_value）

#### 4.4.3 外部 API 对接层

8P 需要对接场所内多个第三方系统，统一通过适配层：

```
products/8p/tools/
  |-- adapters/
  |     |-- base.py              # 适配器基类（超时/重试/错误码映射）
  |     |-- baquan_adapter.py    # 8圈计费系统适配（营收/会员/配置）
  |     |-- diskless_adapter.py  # 无盘系统适配（机位状态/重启）
  |     |-- cashier_adapter.py   # 收银系统适配（库存/销量）
  |
  |-- revenue.py                 # query_revenue tool -> baquan_adapter
  |-- device.py                  # query_devices tool -> diskless_adapter
  |-- shop_config.py             # update_shop_config tool -> baquan_adapter
  |-- inventory.py               # query_inventory tool -> cashier_adapter
  |-- shift_report.py            # generate_shift_report -> 聚合多个 adapter
  |-- escalate.py                # query/resolve_escalate -> PG 视图
```

**适配器设计**：
- 每个场所的 8圈/无盘/收银系统版本可能不同，adapter 通过配置适配
- 统一错误码映射：第三方返回的各种错误统一转为 Agent 能理解的状态
- 超时 5s，失败时 Agent 告知店长"XX 系统暂时无响应"而非报错堆栈

#### 4.4.4 数据隔离（细化 §2.1）

```
8P 可读的 MOII 视图（只读，不碰原表）：
  - v_escalate_events     -- 升级事件（脱敏：去掉用户对话原文，只保留摘要）
  - v_unresolved_questions -- 未解决问题列表
  - v_memory_profiles     -- 用户画像统计聚合（不暴露单用户画像）
  - v_session_stats       -- 对话统计（数量/时长/分类分布，不含原文）

8P 独有的表（8p_ 前缀，MOII 不读）：
  - 8p_audit_log          -- 操作审计（who/when/what/old/new）
  - 8p_shift_reports      -- 交班报告历史
  - 8p_chat_history       -- 8P 自己的对话记录
  - 8p_config_cache       -- 配置快照（方便离线/对比变更）
```

#### 4.4.5 资源优先级

| 资源 | MOII | 8P | 理由 |
|------|------|-----|------|
| **Ollama** | 高优先（实时面客） | 低优先（店长可等 2-3s） | 面客体验不能卡 |
| **PostgreSQL** | 正常连接 | 只读视图 + 独有表 | 8P 不影响 MOII 写入 |
| **Redis** | DB 0, 前缀 `moii:` | DB 1, 前缀 `8p:` | 完全隔离 |

Ollama 优先级实现方式：engine 层的 LLM 调用加 `priority` 参数，8P 请求在 Ollama 并发满时排队等待，不抢占 MOII。

### 4.5 店长端入口形态

> **2026-04-21 定调**：店长端 = **纯 Agent**，不做传统 CRUD 后台。
> 核心能力只有两项：①**修改店铺相关设置**（价格/时段/会员政策等，二次确认）；②**查询报表营收情况**（营收/上座率/交班/设备/库存）。
> 所有能力都通过对话触发，不绑固定 UI 表单。

**UI 形态**：纯对话界面 + Agent 返回结构化数据时渲染为卡片（类 ChatGPT）。
- 不需要仪表盘、不需要多标签页、不需要菜单/知识库编辑页——店长说话就行
- 历史方案里的 `admin/src/pages/shop/`（7 个 CRUD 页）**已 DEPRECATED**

**入口分布**：
| 场景 | 入口 | 连接方式 |
|------|------|---------|
| 场所内（网管/收银台） | 浏览器对话页 | 直连本地 `langgraph-bot8p:8200`，低延迟、离线可用 |
| 场所外（店长手机） | 平台云端只读汇总 | 展示已上报的经营数据 + 升级事件（每小时同步） |

**Phase 1 最小闭环**：云端只读汇总（不等 Agent 全部就绪）。
**Phase 3 启动**：本地对话页（Web，React+TS，可与 moii-web 共用构建产物，路由区分）。

---

## 五、场所 <-> 平台通信协议

### 5.1 设计原则

1. **场所主动 Pull 配置**（沿用 roadmap 决策）
2. **场所主动 Push 数据**（定时批量上报，非实时）
3. **断网不影响场所运行**（本地完整可用）
4. **通信加密 + 签名**（HTTPS + HMAC 防篡改）

### 5.2 同步模型

```
         配置下发（Pull）                    数据上报（Push）
  平台 <---------- 场所              场所 ----------> 平台
  
  GET /api/sync/manifest             POST /api/report/conversations
    -> {version, checksum}           POST /api/report/escalations
  GET /api/sync/download/{path}      POST /api/report/metrics
    -> 配置文件内容                   POST /api/report/unresolved
```

### 5.3 配置下发流程

```
场所 sync-agent（新建，定时任务）
  1. GET /api/sync/manifest  --> 获取最新版本号 + checksum
  2. 本地版本对比
  3. 有更新 --> GET /api/sync/download/{path} 下载配置包
  4. 校验签名（HMAC-SHA256）
  5. 解包覆盖：skills/ / knowledge-base/ / .env 参数
  6. 触发 langgraph-server 热重载（或重启）
  7. 上报同步结果 POST /api/report/sync_ack
```

### 5.4 数据上报流程

```
场所 sync-agent
  1. 定时（每小时 / 可配）从本地 DB 读取增量数据
  2. 脱敏处理（身份证号遮蔽、敏感信息过滤）
  3. 批量 POST 到平台 API
  4. 平台返回 ack + 已接收的 last_id
  5. 本地记录 last_synced_id，下次从此处继续
```

### 5.5 签名协议（正式版）

```
POST /api/report/{resource}
Headers:
  X-Site-Id: {site_id}
  X-Timestamp: {unix_ms}
  X-Signature: HMAC_SHA256(site_secret, "{site_id}\n{timestamp}\n{sha256(body)}")
Content-Type: application/json
Body: {"batch_id": "uuid", "schema_version": 1, "items": [...]}

Response:
  200 {"ack": "uuid", "last_id": 12345}
  401 签名校验失败
  409 batch_id 重复（幂等）
```

**site_secret**：场所注册时平台生成，存在场所本地 .env 中。

---

## 六、容器分发（重点）

> 当前状态：`scripts/release.sh` 手动打 zip -> 人肉传到场所 -> `docker compose up`。
> 目标：平台一键发版 -> 场所自动拉取/更新/回滚，支持灰度、可观测。

### 6.1 现状问题

| 问题 | 影响 |
|------|------|
| 手动打 zip + 手动部署 | 10 家店以上不可维护 |
| 源码直接下发 | 泄露风险 + 场所端需要 build 环境 |
| 无版本管理 | 不知道每个场所跑的是哪个版本 |
| 无灰度 | 全量推 = 全量炸 |
| 无回滚 | 出问题只能人肉 SSH 上去修 |
| 无健康检查 | 更新后不知道是否成功启动 |

### 6.2 目标架构

```
+-------------------------------------------+
|           平台总控（云端）                   |
|                                           |
|  +-------------+  +-------------------+   |
|  | 发版控制台    |  | 容器镜像仓库        |   |
|  | - 版本管理   |  | (Aliyun ACR /      |   |
|  | - 灰度策略   |  |  Harbor 自建)       |   |
|  | - 回滚操作   |  +-------------------+   |
|  | - 状态看板   |           |              |
|  +-------------+           |              |
+-------------------------------------------+
                             | docker pull（HTTPS）
                             v
+-------------------------------------------+
|           场所节点                           |
|                                           |
|  +-------------------+                    |
|  | site-agent        | <-- 场所常驻守护进程  |
|  | - 版本检查         |                    |
|  | - 镜像拉取         |                    |
|  | - compose 滚动更新  |                    |
|  | - 健康检查         |                    |
|  | - 回滚             |                    |
|  | - 状态上报         |                    |
|  +-------------------+                    |
|           |                               |
|  +--------v----------+                    |
|  | docker compose     |                    |
|  | - langgraph-server | (MOII)            |
|  | - 8p-server        | (8P)              |
|  | - postgres/redis   | (共享基础设施)      |
|  +-------------------+                    |
+-------------------------------------------+
```

### 6.3 核心流程

#### 发版流程

```
开发者推 tag (e.g. v0.4.0)
  |
  v
CI/CD（GitHub Actions）
  |-- docker build langgraph-server:v0.4.0
  |-- docker build 8p-server:v0.4.0
  |-- docker push -> 镜像仓库
  |-- 通知平台：新版本可用
  |
  v
运营在平台发版控制台
  |-- 选择版本 v0.4.0
  |-- 选择灰度策略（先 1 家 -> 观察 -> 扩量 -> 全量）
  |-- 点击发布
  |
  v
平台写入 release manifest
  {
    "version": "v0.4.0",
    "images": {
      "langgraph-server": "registry.example.com/moii/langgraph-server:v0.4.0",
      "8p-server": "registry.example.com/moii/8p-server:v0.4.0"
    },
    "compose_override": "...(可选, 新增/删除 service 时)",
    "rollout": {
      "strategy": "canary",
      "targets": ["site-001"],   // 灰度第一批
      "auto_promote_after": 3600 // 1 小时无告警自动扩量
    },
    "checksum": "sha256:...",
    "released_at": "2026-05-01T10:00:00Z"
  }
```

#### 场所拉取更新流程

```
site-agent（场所常驻守护进程，每 5 分钟检查一次）

  1. GET /api/release/manifest?site_id=xxx
     -> 平台返回当前该场所应该跑的版本（考虑灰度）

  2. 对比本地 VERSION 文件
     -> 无更新: sleep，下次再查
     -> 有更新: 进入更新流程

  3. 更新前准备
     - docker pull <new_images>（预拉取，不停服）
     - 校验镜像 digest（防篡改）
     - 备份当前 compose 状态（记录当前镜像 tag）

  4. 滚动更新
     - docker compose up -d --no-deps langgraph-server
       (只更新变化的 service，不重启 postgres/redis)
     - 等待 health check 通过（max 60s）

  5. 健康检查
     - GET langgraph-server:8100/health -> 200
     - GET 8p-server:8200/health -> 200（如果有）
     - 检查日志无 FATAL/CRITICAL

  6. 上报结果
     POST /api/report/update_status
     {
       "site_id": "xxx",
       "version": "v0.4.0",
       "status": "success|failed|rolled_back",
       "health_check": {...},
       "updated_at": "..."
     }

  7. 失败自动回滚
     - health check 不过 -> docker compose up -d --no-deps <old_image>
     - 上报 status: "rolled_back"
     - 平台收到 rolled_back -> 暂停该灰度批次，告警运营
```

### 6.4 镜像仓库选型

| 方案 | 成本 | 国内速度 | 私有化 | 建议 |
|------|------|---------|--------|------|
| **阿里云 ACR 个人版** | 免费（限额） | 快 | 否 | V1 起步用 |
| **阿里云 ACR 企业版** | 约 200/月 | 快 + 加速 | 否 | 规模化后 |
| **Harbor 自建** | 服务器成本 | 看部署位置 | 是 | 有安全合规要求时 |
| Docker Hub | 免费（限速） | 慢（国内拉取不稳） | 否 | 不推荐 |

**建议：V1 用阿里云 ACR 个人版**（免费，拉取快，够用），后续规模化切企业版或自建 Harbor。

### 6.5 site-agent 设计

site-agent 是场所侧的常驻守护进程，负责：
- 版本检查 + 镜像拉取 + compose 更新 + 健康检查 + 回滚 + 状态上报
- **独立于 MOII / 8P 之外**（不能让被更新的服务管自己的更新）

```
site-agent 技术选型：
  - 语言：Go 单二进制（场所 Windows 服务器直接运行，无依赖）
         或 Python + PyInstaller 打包
  - 运行方式：系统服务（systemd / Windows Service）
  - 配置：/etc/site-agent/config.yaml 或 C:\moii\site-agent\config.yaml
  - 日志：本地文件 + 上报平台
```

**config.yaml 示例**：

```yaml
site_id: "site-001"
site_secret: "hmac-secret-xxx"
platform_url: "https://platform.moii.example.com"

# 版本检查
check_interval: 300  # 秒（5 分钟）

# 镜像仓库认证
registry:
  url: "registry.cn-hangzhou.aliyuncs.com/moii"
  username: "${REGISTRY_USER}"
  password: "${REGISTRY_PASS}"

# docker compose 路径
compose:
  file: "/opt/moii/docker-compose.yaml"
  env_file: "/opt/moii/.env.production"
  project: "moii"

# 健康检查
health_check:
  endpoints:
    - name: "langgraph-server"
      url: "http://localhost:8100/health"
      timeout: 10
    - name: "8p-server"
      url: "http://localhost:8200/health"
      timeout: 10
  max_retries: 3
  retry_interval: 10  # 秒

# 自动回滚
auto_rollback: true
rollback_on_health_fail: true
```

### 6.6 灰度发布策略

| 策略 | 描述 | 适用场景 |
|------|------|---------|
| **金丝雀（canary）** | 先推 1-2 家 -> 观察 -> 扩量 -> 全量 | 大版本更新、新功能上线 |
| **百分比（percentage）** | 按比例推（10% -> 30% -> 100%） | 场所数量多（50+）时 |
| **手动（manual）** | 运营逐个场所点击发布 | 特殊配置的场所 |
| **全量（all）** | 一次推所有场所 | 紧急 hotfix |

**灰度流程**：

```
运营选择 canary 策略
  |
  v
Phase 1: 推 1 家（运营指定 or 自动选测试店）
  |-- site-agent 拉取 -> 更新 -> 健康检查 -> 上报
  |-- 平台等待 1h（auto_promote_after）
  |-- 期间运营可在看板观察：错误率/响应时间/用户反馈
  |
  v (1h 无告警自动进入 Phase 2, 或运营手动 promote)
Phase 2: 推 20%
  |-- 同上流程
  |-- 等待 2h
  |
  v
Phase 3: 推 100%
  |
  v
发布完成 -> 平台记录版本历史
```

**紧急回滚**：
```
运营点击"全量回滚到 v0.3.9"
  -> 平台更新 manifest 为 v0.3.9
  -> 所有 site-agent 下次检查时拉取旧版本
  -> 或平台主动 push 通知（WebSocket / 特殊 flag）触发立即检查
```

### 6.7 配置与镜像分离

**核心原则：镜像是通用的，配置是场所特有的。**

```
镜像（全场所统一）                                配置（每场所独立）
  moii/langgraph-server:${MOII_VERSION}           .env.production（场所特有密钥/连接串）
    └─ 双实例：langgraph-moii / langgraph-bot8p   skills/（可能有场所定制 YAML）
  moii/api-server:${MOII_VERSION}                 knowledge-base/（场所定制知识库）
    └─ 五实例：api-server-{billing/maintenance/   site-config.yaml（店名/价格/套餐）
                menu/memory/user}
  postgres:16
  redis:7
```

**更新矩阵**：

| 更新类型 | 触发方 | 影响范围 | 是否重启 |
|----------|--------|---------|---------|
| 镜像更新（代码变更） | 平台 release manifest | 对应 service | 是（滚动） |
| 配置更新（Skill/知识库） | 平台 config manifest | 热重载即可 | 否（信号触发） |
| 环境变量变更 | 平台 / 运维手动 | 对应 service | 是 |
| 基础设施升级（PG/Redis） | 平台 compose_override | 全部 | 是（需维护窗口） |

### 6.8 Docker Compose 管理

场所的 `docker-compose.yaml` 由 site-agent 管理，不再手动编辑。

**compose 模板 + 覆盖层**：

```yaml
# docker-compose.yaml（平台下发的基础模板）
services:
  langgraph-moii:
    image: registry.cn-hangzhou.aliyuncs.com/moii/langgraph-server:${MOII_VERSION}
    restart: unless-stopped
    environment:
      APP: moii
      SERVER_PORT: 8100
    ports:
      - "8100:8100"
    env_file: .env.production
    volumes:
      - whisper-models:/app/.cache/huggingface
      - ./skills:/app/skills:ro
      - ./knowledge-base:/app/knowledge-base:ro
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8100/health"]
      interval: 30s
      timeout: 10s
      retries: 3

  langgraph-bot8p:
    image: registry.cn-hangzhou.aliyuncs.com/moii/langgraph-server:${MOII_VERSION}
    restart: unless-stopped
    environment:
      APP: bot8p
      SERVER_PORT: 8200
    ports:
      - "8200:8200"
    env_file: .env.production
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8200/health"]
      interval: 30s
      timeout: 10s
      retries: 3

  postgres:
    image: postgres:16-alpine
    restart: unless-stopped
    volumes:
      - pg-data:/var/lib/postgresql/data
    env_file: .env.production

  redis:
    image: redis:7-alpine
    restart: unless-stopped
    volumes:
      - redis-data:/data

volumes:
  pg-data:
  redis-data:
  whisper-models:
```

**镜像 tag 由 site-agent 在更新时写入 `.env` 的 `MOII_VERSION`，langgraph-moii 和 langgraph-bot8p 共用同一镜像版本；compose 模板本身不变。**

### 6.9 CI/CD Pipeline

```
GitHub Actions（或 GitLab CI）

trigger: push tag v*

steps:
  1. checkout code
  2. docker build -t moii/langgraph-server:${TAG}    # 供 langgraph-moii / langgraph-bot8p 共用
     docker build -t moii/api-server:${TAG}           # 供 api-server-{billing,maintenance,menu,memory,user} 共用
  3. docker push -> Aliyun ACR
  4. POST /api/release/notify -> 平台 API
     {
       "version": "${TAG}",
       "images": {...},
       "changelog": "从 git tag message 提取",
       "commit": "${SHA}"
     }
  5. 平台创建 release ��录（status: pending）
     运营在控制台确认后才开始灰度推送
```

### 6.10 安全考虑

| 项 | 措施 |
|---|---|
| **镜像完整性** | 推送时记录 digest (sha256)；site-agent 拉取后校验 |
| **仓库认证** | 每个场所独立 pull token（只读），泄露只影响单场所 |
| **通信加密** | 平台 API 全 HTTPS；镜像仓库 TLS |
| **签名** | site-agent 与平台通信走 HMAC-SHA256（同 5.5 节） |
| **最小权限** | site-agent 只有 docker pull + compose up 权限，无 push |
| **审计** | 每次更新操作记录：谁发起、哪个版本、哪些场所、结果 |

### 6.11 监控与告警

平台发版控制���看板：

```
+--------------------------------------------------+
| 发版: v0.4.0                     状态: 灰度中      |
+--------------------------------------------------+
| 场所总数: 50                                       |
| 已更新:    5 (10%)  [#####--------------------]   |
| 成功:      4                                      |
| 失败:      0                                      |
| 已回滚:    1 (site-023, health check 超时)         |
+--------------------------------------------------+
| 场所明细:                                          |
| site-001  v0.4.0  success   2026-05-01 10:05     |
| site-002  v0.4.0  success   2026-05-01 10:06     |
| site-003  v0.4.0  success   2026-05-01 10:07     |
| site-004  v0.4.0  success   2026-05-01 10:08     |
| site-023  v0.3.9  rolled_back  2026-05-01 10:12  |
+--------------------------------------------------+
| [暂停灰度]  [继续推 20%]  [全量回滚]               |
+--------------------------------------------------+
```

**告警规则**：
- 单场所更新失败 -> 通知���营（不阻塞其他场所）
- 灰度批次失败率 > 30% -> 自动暂停灰度 + 告警
- 场所 24h 未上报心跳 -> 离线告警
- 全量推送后 1h 内错误率上升 > 50% -> 建议回滚

### 6.12 安全加固（四方审阅 2026-04-17 补）

> 以下为基建/安全/规模/产品四位架构师联审后确认的必改项。

#### 6.12.1 HMAC 签名增强（修复重放攻击）

原方案签名材料 `site_id + timestamp + sha256(body)` 缺少 nonce，攻击者可在 timestamp 窗口内重放。

**修复后签名协议**：

```
签名材料（覆盖所有请求，含 GET）：
  sign_input = "{method}\n{path}\n{site_id}\n{timestamp}\n{nonce}\n{sha256(body)}"
  signature  = HMAC_SHA256(site_secret, sign_input)

Headers:
  X-Site-Id: {site_id}
  X-Timestamp: {unix_ms}      -- 容差 +-300s，超时拒绝
  X-Nonce: {uuid}             -- 一次性，服务端 5min 去重窗口
  X-Signature: {signature}

GET 请求 body 为空 -> sha256("") = e3b0c44...（固定值）
```

#### 6.12.2 site-agent 最小权限

| 项 | 原设计 | 修复后 |
|---|--------|--------|
| 运行身份 | 未约束 | **受限用户**（非 root / 非 Administrator） |
| .env.production | 可读写 | **只读**（root/Administrator 属主，site-agent 通过 compose env_file 间接引用） |
| docker 权限 | 完整 docker CLI | **仅 pull + compose up/down**（通过 docker 用户组限制或 wrapper 脚本） |
| registry 凭据 | 长期用户名密码 | **短期 token**（阿里云 ACR 临时凭证，12h 有效，site-agent 定时刷新） |
| 镜像验证 | digest 校验 | **+cosign 签名验证**（V2 补，V1 先 digest） |

#### 6.12.3 数据上报脱敏规则

| 数据类型 | 上报内容 | 不上报 |
|----------|---------|--------|
| **对话日志** | 统计摘要（意图分类、满意度评分、是否解决、响应时长） | 对话原文、用户输入原文 |
| **升级事件** | 结构化字段（游戏名/错误码/步骤ID/处置建议） | 用户自由文本做正则脱敏（手机号/身份证/银行卡） |
| **用户画像** | 汇总统计（活跃用户数/画像覆盖率） | 单用户 facts/profiles 原文 |
| **指标** | 全量上报（无 PII） | -- |
| **未解决问题** | 问题文本做正则脱敏 | -- |

**脱敏正则**（场所 sync-agent 上报前执行）：
- 手机号：`1[3-9]\d{9}` -> `1***XXXX****`
- 身份证：`\d{17}[\dXx]` -> `****`
- 银行卡：`\d{16,19}` -> `****XXXX`

#### 6.12.4 健康检查拆分

```
/healthz  (liveness)   -- 进程活着就返回 200
                          compose healthcheck 用这个
                          检查项：进程 PID 存活

/readyz   (readiness)  -- DB + Redis + Ollama 连接正常才返回 200
                          site-agent 更新后验证用这个
                          检查项：DB 连接池 / Redis ping / Ollama /api/tags
```

site-agent 更新流程改为：
1. compose up (liveness 通过 -> 容器启动成功)
2. 等待 readiness 通过 (max 60s, 轮询 /readyz)
3. readiness 超时 -> 自动回滚

#### 6.12.5 Graceful Shutdown

langgraph-server 和 8p-server 必须支持：
- 收到 SIGTERM -> 停止接受新请求
- 等待在途请求完成（max 30s）
- 超时强制退出

compose 配置：
```yaml
services:
  langgraph-server:
    stop_grace_period: 30s   # 给 30s 排空连接
```

#### 6.12.6 site-agent 自更新

site-agent 自身的升级流程（解决"谁来更新更新者"）：

```
1. site-agent 检查平台 manifest 时同时检查 agent_version 字段
2. 有新版本 -> 下载新二进制到临时路径
3. 校验签名（cosign / sha256）
4. Windows: 写入计划任务 -> 延迟 5s 后执行"停旧启新"脚本
   Linux: 写入 /tmp/site-agent-update.sh -> systemd ExecStartPre 触发
5. 新版本启动后上报 agent_version
```

Windows 文件锁问题：不原地覆盖，新旧二进制共存（`site-agent.exe` / `site-agent-new.exe`），由外部脚本做 rename swap。

#### 6.12.7 上报队列与背压

场所侧 sync-agent 加本地暂存队列：

```
上报失败 -> 写入本地 outbox 表（PostgreSQL，与 MOII 共享 DB）
重试策略：指数退避 30s / 1min / 2min / 5min / ... / max 1h
队列上限：
  - 升级事件：不丢弃，累积到平台恢复
  - 指标/日志：超过 10000 条丢弃最旧的（可重采）
  - 未解决问题：不丢弃
平台恢复后分页上报（每批 100 条），避免洪泛
```

#### 6.12.8 场所全量重建（bootstrap）

```
场景：新场所上线 / 灾难恢复 / 服务器更换

1. 新机器安装 Docker + site-agent 二进制（USB 或 curl 一行脚本）
2. site-agent 首次启动 -> 输入 site_id + site_secret（或扫平台二维码注册）
3. GET /api/bootstrap/{site_id}
   -> 返回：compose 模板 + .env 模板 + 镜像列表 + 配置包 URL + DB schema version
4. site-agent 自动执行：
   - docker pull 所有镜像
   - 写 compose + .env
   - docker compose up -d
   - langgraph-server 启动后自动 migrate 空库
5. GET /api/sync/manifest -> 拉取 skills/ + knowledge-base/
6. POST /api/report/bootstrap_complete -> 平台标记场所在线

预计耗时：镜像拉取 5-10min（取决于带宽），端到端 15min 内可用。
Phase 1 必须实现此端点 -- 同时解决"新场所上线"和"灾难重建"两个场景。
```

### 6.13 分期实施（审阅后调整）

| 期 | 能力 | 工时 |
|---|------|------|
| **V1（最小可用）** | CI/CD 构建推镜像 + ACR + site-agent 基础版（检查/拉取/更新/liveness+readiness 双探针/graceful shutdown/自动回滚/上报）+ compose 模板化 + 手动发版 + HMAC 签名增强(含 nonce) + bootstrap 端点 + 上报脱敏 + outbox 队列 | 7-10d |
| **V2（灰度+安全）** | 发版控制台 + 灰度策略 + 一键回滚 + 发版看板 + site-agent 自更新 + cosign 镜像签名 + 短期 registry token | 5-7d |
| **V3（自动化）** | auto_promote + 失败率自动暂停 + 离线告警 + 审计日志 + P2P 镜像加速(Dragonfly, 100 家以上) | 3-5d |

### 6.14 场所实例监听（MQTT + HTTP 混合）

#### 6.14.1 设计目标

平台需要实时掌握每个场所的：
- **部署机状态**：CPU/内存/磁盘/网络、在线/离线
- **容器状态**：每个服务的 running/stopped/restarting、健康检查结果、资源占用
- **业务指标**：对话量/升级率/响应时长（已在 §5 数据上报覆盖，本节不重复）

#### 6.14.2 通信模型：MQTT 实时 + HTTP 批量

| 维度 | MQTT（over WSS, port 443） | HTTP（复用 §5 已有通道） |
|------|---------------------------|------------------------|
| **用途** | 心跳、状态变更、实时指令下发 | 批量指标上报、配置拉取、镜像分发 |
| **方向** | 双向（pub/sub） | 场所 -> 平台（上报）/ 场所 <- 平台（拉取） |
| **频率** | 心跳 30s，状态变更即时 | 指标 5min，日志 1h |
| **协议** | MQTT 3.1.1 over WebSocket（WSS 443） | HTTPS REST（已有 HMAC 签名） |
| **离线处理** | Last Will 消息 + Broker retained message | outbox 队列（§6.12.7） |
| **优势** | 延迟 <1s，连接保持，推送能力 | 大包友好，幂等重试，现有基础 |

**选 MQTT over WSS 的理由**：
- 场所网络环境复杂（NAT、防火墙），WSS 443 穿透性最好
- 不额外开端口，运维友好
- 心跳 30s 间隔的长连接，TCP/TLS 握手只做一次

#### 6.14.3 MQTT Topic 设计

```
# ── 场所 -> 平台（site-agent 发布） ──────────────────

moii/sites/{site_id}/heartbeat          # 心跳（30s 一次）
  payload: {
    "ts": 1713340800,
    "uptime_s": 86400,
    "cpu_pct": 23.5,
    "mem_pct": 61.2,
    "disk_pct": 45.0,
    "net_ok": true
  }

moii/sites/{site_id}/status             # 容器状态变更（事件驱动，非定时）
  payload: {
    "ts": 1713340800,
    "containers": [
      {"name": "langgraph-server", "state": "running", "health": "healthy", "cpu_pct": 12.3, "mem_mb": 256},
      {"name": "db_postgres", "state": "running", "health": "healthy", "cpu_pct": 2.1, "mem_mb": 128},
      {"name": "ollama", "state": "running", "health": "healthy", "gpu_mem_mb": 4096}
    ],
    "compose_version": "v0.3.2",
    "agent_version": "0.1.0"
  }

moii/sites/{site_id}/metrics            # 轻量实时指标（1min 聚合，仅关键数值）
  payload: {
    "ts": 1713340800,
    "chat_count_1m": 3,
    "avg_latency_ms": 1200,
    "escalate_count_1m": 0
  }

moii/sites/{site_id}/ack                # 指令执行结果回复
  payload: {
    "cmd_id": "uuid",
    "status": "success|failed",
    "message": "..."
  }

# ── 平台 -> 场所（平台发布，site-agent 订阅） ────────

moii/sites/{site_id}/commands           # 远程指令
  payload: {
    "cmd_id": "uuid",
    "action": "restart_container|pull_update|collect_logs|health_check|reload_config",
    "params": { "container": "langgraph-server" },
    "timeout_s": 60
  }

# ── Last Will（Broker 自动发布） ──────────────────────

moii/sites/{site_id}/status             # Will Message（连接断开时 Broker 自动发）
  payload: {
    "ts": 0,
    "containers": [],
    "agent_version": "unknown",
    "offline": true,
    "reason": "connection_lost"
  }
  retain: true   # 新订阅者立即看到离线状态
```

**Topic 命名规则**：
- 前缀 `moii/sites/` 统一命名空间，后续 8P 用 `8p/sites/`
- site_id 作为第三级，便于平台按 site 订阅或通配（`moii/sites/+/heartbeat`）
- QoS 1（至少一次）用于 status/commands/ack；QoS 0 用于 heartbeat/metrics（丢一次无影响）

#### 6.14.4 Broker 选型

| 方案 | 优点 | 缺点 | 适用阶段 |
|------|------|------|---------|
| **EMQX Cloud（托管）** | 免运维、自动扩容、WSS 开箱、ACL 完善、国内节点 | 月费（基础版约 200 元/月起） | **V1 推荐** |
| **自建 EMQX** | 免费、可控 | 需运维、占资源、WSS 需配 Nginx | V2+ 场所多时考虑 |
| **HiveMQ Cloud** | 免费层 100 连接 | 海外节点延迟高 | 不推荐 |
| **Mosquitto** | 极轻量 | 功能弱、无集群、无 Dashboard | 开发测试 |

**V1 决策**：EMQX Cloud 基础版，100 连接内免费/低价，WSS + ACL + Dashboard 开箱即用。

#### 6.14.5 site-agent 双栈设计

```
site-agent (Go)
  |
  |-- MQTT Client (paho.mqtt.golang)
  |     |-- 发布: heartbeat(30s) / status(事件) / metrics(1min) / ack
  |     |-- 订阅: commands
  |     |-- 自动重连: 指数退避 1s -> 2s -> 4s -> ... -> 60s cap
  |     |-- Last Will: 注册 offline 消息
  |     |-- 认证: site_id + site_secret (MQTT username/password)
  |
  |-- HTTP Client (复用 §5 通道)
  |     |-- 拉取: /api/sync/manifest, /api/config/{site_id}
  |     |-- 上报: /api/report/metrics (5min批量), /api/report/events
  |     |-- 分发: docker pull (ACR)
  |     |-- 认证: HMAC 签名 (§5.3)
  |
  |-- Docker Manager
  |     |-- docker events 监听 -> 容器状态变更 -> 发布 MQTT status
  |     |-- docker stats 采集 -> 聚合 -> 发布 MQTT heartbeat
  |     |-- compose up/down/pull 操作 -> 响应 commands
  |
  |-- Local State
        |-- 最后一次成功上报时间
        |-- 待发送 outbox 队列（MQTT 断线时暂存）
        |-- 本地 SQLite（agent 自身状态持久化）
```

#### 6.14.6 平台侧处理

```
平台后端
  |
  |-- MQTT Subscriber (emqx-sdk / paho)
  |     |-- 订阅: moii/sites/+/heartbeat, moii/sites/+/status, moii/sites/+/ack
  |     |-- 写入: site_status 表 (最新快照) + site_events 表 (历史)
  |
  |-- MQTT Publisher
  |     |-- 发布: moii/sites/{site_id}/commands
  |     |-- 超时检测: cmd_id 发出后 60s 未收到 ack -> 标记超时
  |
  |-- 告警引擎
  |     |-- 规则1: heartbeat 超过 90s 未更新 -> 疑似离线（黄色）
  |     |-- 规则2: heartbeat 超过 300s 未更新 -> 确认离线（红色）
  |     |-- 规则3: Last Will 收到 -> 立即标记离线
  |     |-- 规则4: 容器 state != running 持续 > 2min -> 容器异常告警
  |     |-- 规则5: CPU > 90% 或 内存 > 90% 持续 > 5min -> 资源告警
  |     |-- 规则6: disk_pct > 85% -> 磁盘告警（场所机器磁盘有限）
  |     |-- 通知: 平台内消息 + 企业微信/钉钉 Webhook（可配）
  |
  |-- Dashboard
        |-- 场所列表: 在线/离线/异常 三态标记
        |-- 场所详情: 实时 CPU/内存/磁盘曲线 + 容器状态列表
        |-- 指令面板: 远程重启容器 / 触发更新 / 收集日志
```

#### 6.14.7 安全约束

| 约束 | 措施 |
|------|------|
| **MQTT 认证** | site_id 作 username，site_secret 作 password；EMQX ACL 限制每个 site 只能 pub/sub 自己的 topic |
| **传输加密** | WSS (TLS 1.2+)，不允许明文 MQTT |
| **payload 大小** | 心跳 <512B，状态 <4KB，指令 <1KB；超限拒绝 |
| **指令鉴权** | commands 中 cmd_id 由平台签发，site-agent 校验来源（EMQX ACL 保证只有平台能发） |
| **频率限制** | 单 site 心跳最高 1次/10s，状态最高 1次/5s；超频 Broker 侧限流 |

#### 6.14.8 分期实施

| 期 | 能力 |
|---|------|
| **V1（随容器分发 V1）** | site-agent 增加 MQTT 心跳 + 容器状态上报 + Last Will；平台增加在线/离线状态页 + 基础告警（离线/容器异常） |
| **V2（随容器分发 V2）** | 远程指令（重启/更新/收集日志）+ 指令超时检测 + 资源告警 + Dashboard 实时曲线 |
| **V3（Phase 4）** | 历史趋势分析 + 容量预测 + 自动扩容建议 + 企业微信/钉钉告警通道 |

---

## 七、平台总控技术选型

### 6.1 后端

| 项 | 选择 | 理由 |
|---|---|---|
| **语言** | Python（FastAPI） | 与场所侧技术栈一致，团队熟悉 |
| **数据库** | PostgreSQL | 与场所侧一致；多租户用 schema 或 site_id 隔离 |
| **缓存** | Redis | 会话/限流/临时数据 |
| **异步任务** | Celery 或 APScheduler | 数据汇聚/报表生成/告警 |
| **对象存储** | MinIO 或 S3 | 配置包/升级包/知识库文件 |
| **API 文档** | FastAPI 自带 OpenAPI | 自动生成 |

### 6.2 前端

| 项 | 选择 | 理由 |
|---|---|---|
| **框架** | React + TypeScript | 生态丰富，组件库多 |
| **UI 库** | Ant Design 或 Arco Design | 中后台场景成熟 |
| **图表** | ECharts 或 Recharts | 数据看板需要 |
| **状态管理** | Zustand 或 Redux Toolkit | 轻量优先 |
| **构建** | Vite | 快 |

### 6.3 部署

| 项 | 选择 | 理由 |
|---|---|---|
| **平台部署** | Docker Compose（初期）/ K8s（规模化后） | 初期简单，后续扩展 |
| **域名/SSL** | 自有域名 + Let's Encrypt | HTTPS 必须 |
| **CDN** | 可选（静态资源加速） | 前端资源分发 |

---

## 八、分期交付计划

### Phase 1（V2.0 -- 约 3-4 周）-- 最小可用平台 + 容器分发 V1

> 四方审阅调整：容器分发 V1 并入 Phase 1（是配置下发的前置条件）；升级事件含店长只读入口。

**目标**：平台能看到所有场所、能下发容器+配置、能看到升级事件（含店长手机只读）。

| 模块 | 功能 | 工时估算 |
|------|------|---------|
| **平台后端骨架** | FastAPI + DB + 鉴权(JWT) + 场所注册 API + HMAC 签名(含 nonce) | 2d |
| **场所管理** | 场所 CRUD + 在线心跳 + 状态页 | 2d |
| **容器分发 V1** | CI/CD 构建推 ACR + site-agent 基础版(检查/拉取/更新/双探针/graceful shutdown/自动回滚/上报) + compose 模板化 + 手动发版 | 7-10d |
| **bootstrap 端点** | `/api/bootstrap/{site_id}` 新场所上线 / 灾难重建一键拉起 | 1d |
| **配置中心 V1** | 配置包上传 + 版本管理 + manifest API | 3d |
| **升级事件** | 场所上报(含脱敏+outbox 队列) + 平台列表/详情/标记处理 + **店长云端只读入口** | 3d |
| **前端 V1** | 场所列表 + 发版控制 + 升级事件列表 + 店长只读页面 | 3d |
| **账户基础** | admin/operator/shopkeeper 三种角色 + JWT | 1d |
| **联调部署** | 平台 + 1 个场所跑通全流程（含 bootstrap 全量重建验证） | 2d |
| **小计** | | **约 24-27d（5-6 人周）** |

### Phase 2（V2.1 -- 约 3-4 周）-- 数据可视化 + 容器分发 V2

| 模块 | 功能 | 工时估算 |
|------|------|---------|
| **数据上报** | 场所定时上报对话统计/指标/未解决问题（对话原文不上报，只传摘要） | 2d |
| **数据看板** | 对话量/故障解决率/升级率/响应时长/按店对比 | 3d |
| **知识库管理** | 在线编辑通用 FAQ / 故障 YAML / 下发到场所 | 3d |
| **未解决问题** | 跨店汇总 + 批量处理 + 回填答案下发 | 2d |
| **告警** | 场所离线告警 / 升级事件高频告警 / 更新失败告警 | 1d |
| **容器分发 V2** | 发版控制台 + 灰度策略(canary/percentage) + 一键回滚 + 发版看板 + site-agent 自更新 + cosign 镜像签名 | 5-7d |
| **小计** | | **约 16-18d（3-4 人周）** |

### Phase 3（V2.2 -- 约 2-3 周）-- 8P 店长端完整功能

| 模块 | 功能 | 工时估算 |
|------|------|---------|
| **共架构重构** | langgraph-server 拆��� core/engine/apps 三层 + MOII 回归验证 | 3d |
| **8P Agent 骨架** | apps/8plusbot/ 入口 + router prompt + 人设 prompt + 二次确认流程 | 2d |
| **适配器层** | 8圈/无盘/收银系统 adapter + 统一错误码 | 2d |
| **P0 工具** | query_revenue + generate_shift_report + query/resolve_escalate + update_shop_config | 3d |
| **8P 独有表** | 8p_audit_log / 8p_shift_reports / 8p_chat_history + MOII 只读视图 | 1d |
| **店长端 UI** | 对话界面 + 数据卡片渲染（云端 + 本地双入口） | 2d |
| **Docker 集成** | 同镜像 PRODUCT=8p 启动 + compose 编排 | 0.5d |
| **小计** | | **约 13.5d（3 人周）** |

### Phase 4（V2.3+）-- 增强

- 容器分发 V3：auto_promote + 失败率自动暂停 + P2P 镜像加速(Dragonfly, 100 家以上)
- 设备监控（机位在线率/桌宠状态）
- RBAC 扩展（代理商角色）
- 8P 网管工具（MCP 远程操作）
- 平台 DB RLS（Row Level Security）强制多租户隔离
- 隐私合规：用户协议弹窗 + 云端数据 90 天保留期限
- 模型蒸馏平台（V3 roadmap）

---

## 九、待决策项

| # | 决策项 | 选项 | 影响 | 建议 |
|---|--------|------|------|------|
| 1 | **8P 店长端入口形态** | Web / 微信小程序 / 集成桌宠 | 前端工作量 + 用户体验 | V1 先 Web |
| 2 | **平台前端框架** | React / Vue | 团队技能 + 生态 | 看团队熟悉度定 |
| 3 | **配置存储** | Git 仓库 / 对象存储(MinIO) / DB | 复杂度 vs 灵活性 | 初期 DB + 文件系统，后切 MinIO |
| 4 | **数据看板** | 自研 / 嵌入 Metabase / Grafana | 开发量 vs 定制度 | 初期自研简单图表，复杂分析嵌 Metabase |
| 5 | **场所 -> 平台通信频率** | 实时 / 5分钟 / 1小时 | 带宽 vs 时效性 | 指标 5min，日志 1h，升级事件准实时(1min) |
| 6 | **Phase 1 谁来做** | 邓晖 / 陈雪松 / 新人 | 进度 vs 现有产能 | 邓晖出架构+骨架，陈雪松做 CRUD + 前端 |
| 7 | **8P 与 MOII 的关系** | fork / 独立 / 共架构 | 代码复用 vs 解耦 | **已落地：共架构** — langgraph-server 内部 core/engine 公共层 + apps/moii + apps/bot8p，同镜像两容器（langgraph-moii / langgraph-bot8p，见 §4.2） |
| 8 | **Phase 1 启动时间** | W5 / W6 / 更后 | W4 桌宠主链路优先 | W5 出架构, W6 开写 |
| 9 | **镜像仓库** | 阿里云 ACR / 腾讯 TCR / 自建 Harbor | 成本 + 国内速度 + 私有化 | V1 阿里云 ACR 个人版（免费），规模化后切企业版 |
| 10 | **site-agent 语言** | Go 单二进制 / Python+PyInstaller | 部署便捷性 vs 团队技能 | Go（无运行时依赖，Windows/Linux 双平台交叉编译） |
| 11 | **灰度自动化程度** | 全手动 / 半自动（auto_promote）/ 全自动 | 安全 vs 运营负担 | V1 手动，V2 半自动（无告警自动扩量） |
| 12 | **compose 模板管理** | 平台统一下发 / 场所本地维护 | 一致性 vs 灵活性 | 平台下发基础模板，场所可加 override 层 |
| 13 | **离线场所更新** | USB 离线包 / 忽略 | 特殊场所（无外网） | V1 不管，后续出离线包工具 |
| 14 | **隐私合规** | 首次弹窗告知 / 默认开启上报 / 可关闭 | 《个人信息保护法》第十三条 | Phase 1 对话原文不上报；Phase 4 补用户协议弹窗 + 90 天保留 |
| 15 | **平台 DB 多租户隔离** | site_id 行过滤 / schema 隔离 / RLS | 安全 vs 复杂度 | V1 site_id + API 层校验；Phase 4 补 RLS |
| 16 | **场所实例监听** | MQTT 实时心跳+状态 + HTTP 批量上报 / 纯 HTTP 轮询 / 无 | 运维可见性 | **MQTT+HTTP 混合**（见 6.14 节），V1 随容器分发一起做 |
| 17 | **MQTT Broker** | EMQX Cloud 托管 / 自建 EMQX / Mosquitto | 成本 vs 运维 | V1 用 EMQX Cloud 基础版（免运维+WSS 开箱），规模化后考虑自建 |

---

## 十、与现有系统的关系

### 不可信代码的处置

| 代码 | 处置 |
|------|------|
| `admin/src/pages/shop/`（店长后台 CRUD 页面） | **已标记 DEPRECATED**（2026-04-21）。店长端定调为纯 Agent 形态，不做 CRUD 后台。见 `admin/src/pages/shop/DEPRECATED.md` |
| `admin/src/pages/platform/`（平台管理员 UI） | 保留，Phase 1 继续演进（场所列表/发版/升级事件等） |
| `agent-shopkeeper/`（旧独立仓） | **已标记 DEPRECATED**（2026-04-21）。8P 走 `langgraph-server/apps/bot8p/`（容器 langgraph-bot8p）。见 `agent-shopkeeper/DEPRECATED.md` |
| `qq-adapter/`（dify_client agent 模式） | agent mode 随 agent-shopkeeper 一起 deprecated；QQ 机器人整体暂缓 |
| `platform_sync/` | HMAC 签名思路可参考，代码重写 |

### 可复用的部分

| 代码 | 复用方式 |
|------|---------|
| `db_pool.py` 连接池 + 表结构 | 移入 core/，两个 app 共用 |
| `config.py` 配置模式 | 拆分为 core/config.py（通用）+ apps/X/config.py（专属） |
| `providers/` STT/TTS | 保持 providers/（公共层），8P 若需语音直接用 |
| `/admin/unresolved` API | 平台数据上报的数据源 |
| `/admin/metrics` API | 平台指标采集的数据源 |
| `escalate_events` 表 | 8P + 平台共享读写 |

---

## 十一、文档索引

| 文档 | 路径 | 关系 |
|------|------|------|
| 架构路线图 v1.1 | `docs/architecture/architecture-roadmap.md` | 核心原则来源 |
| 语音代理设计 | `docs/architecture/voice_proxy_design.md` | 场所侧语音能力 |
| W4 任务规划 | `docs/workplans/2026-04/W4_邓晖任务规划_2026-04-20.md` | guidance/escalate 设计 |
| STT/TTS 决策 | `docs/guides/product-design/stt_tts_现状与决策_2026-04-14.md` | 语音技术选型 |
| 本文档 | `docs/architecture/platform_management_design.md` | 平台管理侧总设计 |

---

**起草**: 2026-04-17 v1 初稿
**下次更新**: 待团队评审后刷新待决策项
