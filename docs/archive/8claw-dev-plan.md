# 8claw MVP 开发计划

> 版本：v1.0 | 日期：2026-03-24 | 状态：规划中

---

## 一、项目现状回顾

### 已完成

| 模块 | 状态 | 说明 |
|------|------|------|
| Dify Chatflow v4 DSL | ✅ 已验证 | 5路意图分类 + FunctionCalling Agent，16/16 测试通过 |
| Mock API 服务 | ✅ 已完成 | FastAPI，8个 operationId，Docker 容器化 |
| 知识库 | ✅ 已导入 | 游戏推荐 KB + FAQ KB |
| Docker Compose | ✅ 已配置 | Dify 全套 + Mock API + host Ollama 互通 |
| 自动化测试 | ✅ 已完成 | test-v4.py，Dify Chat API blocking 模式 |
| 技术验证报告 | ✅ 已生成 | docs/8claw-v4-tech-report.md |

### 待开发

| 模块 | 优先级 | 说明 |
|------|--------|------|
| LobeChat 客户端 | P0 | 电竞馆风格 UI，对接 Dify 后端 |
| 真实业务 API | P1 | 替换 Mock API，对接电竞馆管理系统 |
| 用户认证体系 | P1 | 电竞馆会员卡/手机号登录 |
| 运维监控 | P2 | 日志、告警、性能监控 |

---

## 二、整体架构设计

### 2.1 系统架构图

```
┌─────────────────────────────────────────────────────────┐
│                    电竞馆客户机 (Browser)                    │
│                  http://192.168.x.x:3210                 │
└───────────────────────┬─────────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────────┐
│              LobeChat (Docker Container)                  │
│  ┌─────────────────────────────────────────────────┐    │
│  │  Next.js App (SSR + API Routes)                  │    │
│  │  ├── 电竞馆主题 UI（赛博朋克风格）                    │    │
│  │  ├── 8claw 预置 Assistant                        │    │
│  │  ├── 云端大模型 Provider (OpenAI/Claude/通义)     │    │
│  │  └── Dify Provider (via dify2openai adapter)     │    │
│  └─────────────────────────────────────────────────┘    │
│  PostgreSQL │ MinIO │ Casdoor (Auth)                     │
└───────┬─────────────────────────┬───────────────────────┘
        │                         │
┌───────▼──────────┐   ┌─────────▼────────────────────────┐
│  dify2openai     │   │  Cloud LLM API                    │
│  Adapter (Docker)│   │  (OpenAI / Claude / 通义千问)      │
│  :3000           │   └───────────────────────────────────┘
└───────┬──────────┘
        │
┌───────▼─────────────────────────────────────────────────┐
│              Dify Platform (Docker)                       │
│  ┌──────────────────────────────────────────────────┐   │
│  │  8claw Chatflow v4                                │   │
│  │  ├── 意图分类器 (5路)                              │   │
│  │  ├── 计费/运维/点单 Agent (FunctionCalling)        │   │
│  │  ├── 游戏推荐 LLM (知识库增强)                     │   │
│  │  └── FAQ Agent (工具 + 知识库混合)                 │   │
│  └──────────────────────────────────────────────────┘   │
│  API :80 │ Worker │ Sandbox │ Plugin Daemon              │
└───────┬──────────────────────┬──────────────────────────┘
        │                      │
┌───────▼──────────┐   ┌──────▼───────────────────────────┐
│  8claw Mock API  │   │  Ollama (宿主机)                   │
│  (Docker) :8000  │   │  qwen2.5:7b  :11434               │
│  → 后期替换为     │   │  host.docker.internal              │
│    真实业务 API   │   └──────────────────────────────────┘
└──────────────────┘
```

### 2.2 关键技术决策

#### Dify ↔ LobeChat 对接方案：dify2openai Adapter

**选型理由：**
- 8claw Chatflow 是完整的对话式 AI（非单纯工具调用），需要作为 chat provider 接入
- LobeChat 原生支持 OpenAI 兼容协议的 provider
- dify2openai 将 Dify Chat API 转换为 `/v1/chat/completions` 标准格式
- 支持 streaming，用户体验与原生 OpenAI 一致
- MCP Server 方案更适合"把 Dify 当工具用"的场景，不适合我们的完整对话流

**备选方案对比：**

| 方案 | 优点 | 缺点 | 适用场景 |
|------|------|------|----------|
| dify2openai adapter | 最简单，LobeChat 原生兼容 | 需要额外容器，SSE 格式可能有差异 | 完整对话流 ✅ |
| MCP Server | 官方支持，灵活 | Dify 变成"工具"而非"聊天对象" | 工具调用场景 |
| 直接二开 LobeChat | 最灵活 | 工作量大，维护成本高 | 深度定制 |

#### 混合模型路由策略

| 场景 | 模型 | Provider | 说明 |
|------|------|----------|------|
| 8claw 电竞馆助手 | qwen2.5:7b | Dify → Ollama (本地) | 核心业务，低延迟，免费 |
| 通用聊天/编程辅助 | GPT-4o / Claude | 云端 API | 高质量通用对话，按需付费 |
| 轻量快速问答 | qwen2.5:7b | Ollama 直连 | 简单问题走本地，省成本 |

---

## 三、功能需求规划

### 3.1 MVP 核心功能（Phase 1）

#### 客户端 UI

- **电竞馆主题界面**：赛博朋克/电竞风格，深色主题，霓虹色调
- **预置 8claw Assistant**：默认 Agent，头像/名称/系统提示词预配置
- **快捷入口面板**：常见问题快捷按钮（余额查询、套餐查询、报修、推荐游戏）
- **多 Provider 切换**：8claw 助手 / 通用 AI 一键切换

#### 对话能力

- 计费查询：余额、消费记录、套餐详情
- 运维报修：设备状态查询、故障报修
- 点单服务：商品列表、热销推荐
- 游戏推荐：基于知识库的个性化推荐
- FAQ 问答：价格、营业时间、WiFi 等常见问题

#### 基础设施

- Docker Compose 一键部署（所有服务编排）
- 用户认证（Casdoor，会员卡号登录）
- 文件存储（MinIO，头像/上传文件）

### 3.2 增强功能（Phase 2）

- **消息通知**：设备维修进度推送、余额不足提醒
- **多语言支持**：中英文切换（考虑外籍玩家）
- **使用统计面板**：管理员视角，查看 AI 使用频次、热门问题
- **会员积分系统**：AI 互动积分、兑换优惠
- **语音输入**：集成 STT，语音问答

### 3.3 运营功能（Phase 3）

- **A/B 测试框架**：不同 prompt 策略对比
- **知识库管理后台**：电竞馆管理员可自行更新游戏库/FAQ
- **API 对接真实系统**：替换 Mock API，连接电竞馆管理软件（万象/pubwin）
- **多门店支持**：SaaS 化，不同门店独立配置

---

## 四、基础设施与 Docker 编排

### 4.1 完整服务清单

```yaml
# 新增服务（在现有 docker-compose.yaml 基础上）
services:
  # ========== LobeChat 客户端 ==========
  lobechat:
    image: lobehub/lobe-chat-database:latest
    container_name: 8claw-lobechat
    restart: always
    ports:
      - "3210:3210"
    environment:
      - APP_URL=http://localhost:3210
      - DATABASE_URL=postgresql://user:pass@lobechat-db:5432/lobechat
      - S3_ENDPOINT=http://minio:9000
      - S3_BUCKET_NAME=lobechat
      - S3_ACCESS_KEY_ID=minioadmin
      - S3_SECRET_ACCESS_KEY=minioadmin
      - S3_ENABLE_PATH_STYLE=1
      - NEXT_AUTH_SSO_PROVIDERS=casdoor
      - AUTH_CASDOOR_ISSUER=http://casdoor:8000
      # Dify Provider (via adapter)
      - OPENAI_PROXY_URL=http://dify2openai:3000/v1
      - OPENAI_API_KEY=app-Xq9v8iDKvO2VHBYaI3yHhUIk
      # Ollama 直连
      - OLLAMA_PROXY_URL=http://host.docker.internal:11434
    extra_hosts:
      - "host.docker.internal:host-gateway"
    depends_on:
      - lobechat-db
      - minio
      - dify2openai
    networks:
      - default

  # ========== LobeChat 数据库 ==========
  lobechat-db:
    image: pgvector/pgvector:pg16
    container_name: 8claw-lobechat-db
    restart: always
    environment:
      - POSTGRES_USER=user
      - POSTGRES_PASSWORD=pass
      - POSTGRES_DB=lobechat
    volumes:
      - ./volumes/lobechat-db:/var/lib/postgresql/data
    networks:
      - default

  # ========== MinIO 对象存储 ==========
  minio:
    image: minio/minio:latest
    container_name: 8claw-minio
    restart: always
    ports:
      - "9000:9000"
      - "9001:9001"
    environment:
      - MINIO_ROOT_USER=minioadmin
      - MINIO_ROOT_PASSWORD=minioadmin
      - MINIO_API_CORS_ALLOW_ORIGIN=*
    volumes:
      - ./volumes/minio-data:/data
    command: server /data --console-address ":9001"
    networks:
      - default

  # ========== Casdoor 认证 ==========
  casdoor:
    image: casbin/casdoor:latest
    container_name: 8claw-casdoor
    restart: always
    ports:
      - "8001:8000"
    environment:
      - RUNNING_IN_DOCKER=true
    volumes:
      - ./volumes/casdoor:/conf
    depends_on:
      - lobechat-db
    networks:
      - default

  # ========== Dify → OpenAI 适配器 ==========
  dify2openai:
    image: fatwang2/dify2openai:latest  # 或自行构建
    container_name: 8claw-dify2openai
    restart: always
    ports:
      - "3000:3000"
    environment:
      - DIFY_API_URL=http://nginx:80/v1
      - BOT_TYPE=Chat
    networks:
      - default
```

### 4.2 网络拓扑

```
┌─ default network ──────────────────────────────┐
│                                                 │
│  lobechat ──→ dify2openai ──→ nginx ──→ api    │
│     │              │                    │       │
│     ├──→ lobechat-db                    ├──→ db │
│     ├──→ minio                          ├──→ redis
│     ├──→ casdoor                        │       │
│     └──→ host.docker.internal:11434     │       │
│            (宿主机 Ollama)              │       │
│                                          │       │
│  mock-api ←─── api (via plugin tools) ──┘       │
└─────────────────────────────────────────────────┘
```

### 4.3 端口规划

| 服务 | 端口 | 说明 |
|------|------|------|
| LobeChat | 3210 | 客户端 Web UI（面向用户） |
| Dify Web | 80 (Nginx) | Dify 管理后台（面向管理员） |
| dify2openai | 3000 | API 适配器（内部） |
| Mock API | 8000 | 业务 API（内部） |
| MinIO API | 9000 | 对象存储（内部） |
| MinIO Console | 9001 | 存储管理（面向管理员） |
| Casdoor | 8001 | 认证管理（面向管理员） |
| Ollama | 11434 | 宿主机，模型推理（内部） |
| PostgreSQL (Dify) | 5432 | 数据库（内部） |
| PostgreSQL (LobeChat) | - | 数据库（内部，不暴露） |

---

## 五、团队分工方案

### 5.1 角色划分

| 角色 | 职责 | 技术栈 |
|------|------|--------|
| **前端工程师 A** | LobeChat 主题定制、UI 组件开发 | React, Next.js, TypeScript, Tailwind |
| **前端工程师 B** | LobeChat 插件开发、自定义页面 | React, LobeChat Plugin SDK |
| **后端工程师 A** | dify2openai 适配器、API 网关 | Rust/Node.js, Docker |
| **后端工程师 B** | 真实业务 API 开发（替换 Mock） | Python/FastAPI, 电竞馆管理系统对接 |
| **AI 工程师** | Dify Chatflow 优化、知识库维护、Prompt 调优 | Dify, Ollama, Prompt Engineering |
| **DevOps** | Docker 编排、CI/CD、监控告警 | Docker, GitHub Actions, Prometheus |
| **产品/项目经理** | 需求管理、进度协调、用户反馈 | - |

### 5.2 协作模式

```
Git 仓库结构：
8claw/
├── dify/                    # Dify 配置与 DSL
│   └── dsl/
├── lobechat/                # LobeChat 定制
│   ├── theme/               # 主题文件
│   ├── plugins/             # 自定义插件
│   └── config/              # 环境配置
├── adapter/                 # dify2openai 适配层
├── mock-api/                # Mock API（现有）
├── business-api/            # 真实业务 API（新建）
├── docs/                    # 文档
├── tests/                   # 测试
├── docker-compose.yaml      # 总编排
└── .github/workflows/       # CI/CD
```

---

## 六、开发路线图

### Phase 1：基础搭建（第 1-2 周）

| 任务 | 负责人 | 交付物 |
|------|--------|--------|
| 部署 LobeChat database 版 | DevOps | 可运行的 LobeChat 实例 |
| 部署 dify2openai 适配器 | 后端 A | Dify Chatflow 可通过 LobeChat 对话 |
| 配置 Casdoor 认证 | DevOps | 用户注册/登录流程 |
| 配置 MinIO 存储 | DevOps | 文件上传可用 |
| 预置 8claw Assistant | AI 工程师 | LobeChat 内默认显示 8claw 助手 |
| 验证端到端对话链路 | 全员 | 从 LobeChat → dify2openai → Dify → Ollama 全链路通 |

**里程碑：用户可通过 LobeChat 与 8claw AI 助手正常对话**

### Phase 2：主题定制（第 3-4 周）

| 任务 | 负责人 | 交付物 |
|------|--------|--------|
| 设计电竞馆风格 UI 主题 | 前端 A | 赛博朋克配色、字体、图标方案 |
| 实现 LobeChat 主题覆盖 | 前端 A | 深色基调 + 霓虹高亮色 |
| 开发快捷入口面板 | 前端 B | 常见问题快捷按钮组件 |
| 自定义欢迎页面 | 前端 B | 电竞馆品牌 Logo + 功能引导 |
| 多 Provider 配置 | 后端 A | 8claw 助手 + 云端模型并存 |
| Chatflow 提示词二次优化 | AI 工程师 | 提升回复质量和一致性 |

**里程碑：具有电竞馆品牌特色的 AI 助手客户端**

### Phase 3：功能完善（第 5-7 周）

| 任务 | 负责人 | 交付物 |
|------|--------|--------|
| 开发 LobeChat 自定义插件 | 前端 B | 余额卡片、设备状态可视化 |
| 真实业务 API 第一批对接 | 后端 B | balance_query, package_query 连通 |
| 会员卡认证集成 | 后端 A + DevOps | 电竞馆会员卡 → Casdoor 映射 |
| 对话历史与用户画像 | 后端 A | 基于 PostgreSQL 的对话持久化 |
| 压力测试与性能优化 | DevOps | 50 并发用户稳定运行 |
| 知识库持续扩充 | AI 工程师 | 游戏库 + FAQ 扩至 500+ 条目 |

**里程碑：可在真实电竞馆环境试运行的完整 MVP**

### Phase 4：运营上线（第 8-10 周）

| 任务 | 负责人 | 交付物 |
|------|--------|--------|
| 全量业务 API 对接 | 后端 B | 8 个接口全部连通真实系统 |
| 监控告警部署 | DevOps | Prometheus + Grafana |
| 管理员后台（使用统计） | 前端 A | AI 使用频次、热门问题统计 |
| 用户反馈系统 | 前端 B | 对话评价、问题上报 |
| 安全审计 | 全员 | API 鉴权、数据脱敏、网络隔离 |
| 第一家门店试运行 | 产品 | 真实用户反馈收集 |

**里程碑：第一家电竞馆正式上线运营**

---

## 七、技术风险与应对

### 7.1 已识别风险

| 风险 | 等级 | 影响 | 应对策略 |
|------|------|------|----------|
| dify2openai SSE 格式兼容性 | 高 | 流式响应异常/乱码 | Phase 1 立即验证；备选：自建 adapter |
| Ollama 7b 并发性能 | 高 | 多用户同时提问卡顿 | 测试并发上限；考虑模型队列或多 Ollama 实例 |
| LobeChat 版本升级兼容性 | 中 | 主题/插件可能失效 | 锁定版本号；建立升级验证流程 |
| Casdoor 与电竞馆系统集成 | 中 | 认证流程不顺 | 预研电竞馆管理软件 API；备选：独立用户体系 |
| 电竞馆网络环境复杂 | 低 | DNS/防火墙问题 | 全部走内网 IP；避免依赖外部 DNS |

### 7.2 技术验证优先级（Phase 1 必须完成）

1. **dify2openai adapter 端到端验证** — 这是最大的不确定性
   - 测试 streaming 响应是否正常
   - 测试 conversation_id 是否正确维护
   - 测试长对话是否稳定

2. **LobeChat 主题定制可行性验证**
   - 确认 CSS-in-JS 主题覆盖范围
   - 确认自定义页面/组件的注入方式

3. **Ollama 并发压测**
   - 10/20/50 并发请求下的响应延迟
   - GPU 显存和内存占用监控

---

## 八、开发环境要求

### 8.1 开发机配置

| 项目 | 最低配置 | 推荐配置 |
|------|----------|----------|
| CPU | 8 核 | 16 核 |
| 内存 | 16 GB | 32 GB |
| GPU | 无（云端推理） | NVIDIA RTX 3060 12GB+ |
| 存储 | 100 GB SSD | 256 GB NVMe |
| OS | Ubuntu 22.04 / macOS | Ubuntu 22.04 |

### 8.2 生产环境配置（单门店）

| 项目 | 配置 | 说明 |
|------|------|------|
| CPU | 16 核 | Dify + LobeChat + 其他服务 |
| 内存 | 32 GB | Ollama 推理需要较大内存 |
| GPU | NVIDIA RTX 4060 8GB+ | qwen2.5:7b 推理加速 |
| 存储 | 512 GB NVMe | 模型文件 + 数据库 + 日志 |
| 网络 | 千兆内网 + 稳定外网 | 内网低延迟 + 外网调云端模型 |

---

## 九、下一步行动（立即启动）

### 本周目标

1. **搭建 dify2openai adapter**，验证 Dify Chatflow 能否通过 OpenAI 兼容协议正常对话
2. **部署 LobeChat database 版**，配置指向 adapter 的 provider
3. **端到端链路验证**：LobeChat → dify2openai → Dify → Ollama → 回复到 LobeChat
4. **记录所有踩坑点**，更新技术验证文档

### 验收标准

- [ ] 在 LobeChat 中选择 "8claw 助手"，发送"我的卡号是 C001，查一下余额"，能正确返回计费信息
- [ ] 发送"PC003 蓝屏了"，能自动识别 machine_id 并调用运维工具
- [ ] 发送"推荐个 FPS 游戏"，能基于知识库返回游戏推荐
- [ ] 流式输出正常，无乱码或截断
- [ ] 连续对话 10 轮以上不丢失上下文
