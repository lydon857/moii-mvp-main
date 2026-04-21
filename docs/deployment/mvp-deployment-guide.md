# MOII MVP 部署指南

> **版本:** v2.4 | **日期:** 2026-03-27
>
> 本文档对应 `docker-compose.yaml` 实际架构，与官网 config.html 配合使用。

---

## 架构总览

```
顾客浏览器
    ↓ :3001
webapp-conversation（前端，直连 Dify）
    ↓
Nginx (:80)
    ↓
Dify API / Web（AI 平台）
    ├── Chatflow v7（意图分类 → 5个Agent）
    ├── 知识库 RAG（Weaviate 向量检索）
    └── 工具调用 ↓
        │
        ├── langgraph-server/（单镜像 + APP 环境变量多实例）
        │     ├── langgraph-moii   (:8100)  墨一桌宠 Agent（APP=moii）
        │     └── langgraph-bot8p  (:8200)  8P 店长 Agent（APP=bot8p）
        │           └─→ 下游 api-server/* 业务接口
        │
        └── api-server/（单镜像 + APP 环境变量多实例，共享 core/）
              ├── api-server-billing      (:8001)  计费（代理 FEE_API_HOST）
              ├── api-server-maintenance  (:8002)  运维（PostgreSQL）
              ├── api-server-menu         (:8003)  菜单（PostgreSQL）
              ├── api-server-memory       (:8004)  用户记忆（PostgreSQL / moii DB）
              └── api-server-user         (:8015→:8005)  用户信息（代理 FEE_API_HOST）

Ollama（本地模型，独立部署）
    ↓ :11434
    qwen2.5:7b（本地推理）

PostgreSQL（数据库 + pgvector 向量）
Redis（缓存）
```

> **架构说明：**
> - `api-server/` 采用 monorepo 多 app 模式：单个 Docker 镜像 + `APP` 环境变量区分实例（billing/maintenance/menu/memory/user），共享 `core/`（app_factory/db/http/health/log）。
> - `langgraph-server/` 同样是单镜像多实例：`langgraph-moii` 和 `langgraph-bot8p` 共用 `moii/langgraph-server:latest`，通过 `APP` 环境变量启动不同 app。
> - 旧的 `mock-api-*`、`agent-shopkeeper`、`mcp-server` 独立服务已下线，MCP 能力收敛到各 app 的 `mcp_server.py` 节点。

---

## 服务清单

### 核心服务（docker-compose up 默认启动）

| 服务 | 端口 | 用途 | 验证方式 |
|------|------|------|---------|
| **nginx** | 80 | Dify 反向代理 | `curl http://localhost` |
| **api** | 5001(内部) | Dify 后端 API | docker-compose logs api |
| **web** | 3000(内部) | Dify 管理后台 | 通过 nginx :80 访问 |
| **worker** | — | Dify 异步任务 | docker-compose logs worker |
| **db_postgres** | 5432 | 主数据库 + pgvector | `docker-compose exec db_postgres pg_isready` |
| **redis** | 6379 | 缓存 | `docker-compose exec redis redis-cli ping` |
| **weaviate** | 8080(内部) | 向量数据库(RAG) | docker-compose logs weaviate |
| **sandbox** | — | Dify 代码沙箱 | — |
| **plugin_daemon** | — | Dify 插件 | — |
| **ssrf_proxy** | — | 安全代理 | — |
| **api-server-billing** | 8001 | 计费（代理 8圈 FEE_API_HOST） | `curl http://localhost:8001/health` |
| **api-server-maintenance** | 8002 | 无盘运维（PostgreSQL） | `curl http://localhost:8002/health` |
| **api-server-menu** | 8003 | 菜单（PostgreSQL） | `curl http://localhost:8003/health` |
| **api-server-memory** | 8004 | 用户记忆（PostgreSQL / moii DB） | `curl http://localhost:8004/health` |
| **api-server-user** | 8015→8005 | 用户信息（代理 8圈 FEE_API_HOST） | `curl http://localhost:8015/health` |
| **langgraph-moii** | 8100 | 墨一桌宠 Agent（APP=moii） | `curl http://localhost:8100/health` |
| **langgraph-bot8p** | 8200 | 8P 店长 Agent（APP=bot8p） | `curl http://localhost:8200/health` |

### 独立部署（不在 docker-compose 里）

| 服务 | 端口 | 说明 |
|------|------|------|
| **Ollama** | 11434 | 本地模型推理，需单独安装（见下方教程） |
| **webapp-conversation** | 3001 | 前端，`npm run dev` 或独立 Docker 部署 |

### 计划中（暂未完成）

| 服务 | 说明 | 状态 |
|------|------|------|
| **LobeChat** | 另一个前端方案，通过 dify2openai 适配器连接 | 🚧 暂未启用 |
| **dify2openai 适配器** | LobeChat 等 OpenAI 兼容前端的协议转换 | 🚧 随 LobeChat 启用 |

---

## 部署步骤

### 步骤一：环境准备

**硬件要求：**
| 项目 | 最低 | 推荐 |
|------|------|------|
| CPU | 8 核 | 16 核 |
| 内存 | 16 GB | 32 GB |
| 显卡 | — | NVIDIA RTX 4060 8GB+（Ollama 用） |
| 硬盘 | 100 GB SSD | 256 GB NVMe |

**软件要求：**
- Docker 24+ 和 Docker Compose v2+
- Node.js 18+（webapp-conversation 用）
- NVIDIA 驱动 + CUDA（如果跑 Ollama GPU 推理）

```bash
# Ubuntu 安装 Docker
curl -fsSL https://get.docker.com | sh
sudo systemctl enable --now docker

# 验证
docker --version
docker compose version
```

### 步骤二：克隆项目

```bash
git clone https://github.com/Michael00911/8moii-mvp.git
cd 8moii-mvp
```

### 步骤三：配置环境变量

```bash
cp .env.example .env
```

编辑 `.env`，**必须修改**以下项：

```bash
# 安全密钥（必改，不要用默认值）
SECRET_KEY=your-random-secret-key-here

# 数据库密码（必改）
DB_PASSWORD=your-strong-db-password

# Redis 密码（必改）
REDIS_PASSWORD=your-strong-redis-password

# Dify API Key（步骤五中从 Dify 后台获取）
DIFY_API_KEY=app-xxxx
```

### 步骤四：启动核心服务

```bash
# 启动所有服务（首次拉取镜像较慢，约 5-10 分钟）
docker compose up -d

# 查看启动状态
docker compose ps

# 确认所有服务为 running
docker compose logs -f --tail 50
```

**验证核心服务：**

```bash
# Dify 后台（浏览器打开）
open http://localhost

# api-server 健康检查
curl http://localhost:8001/health   # api-server-billing
curl http://localhost:8002/health   # api-server-maintenance
curl http://localhost:8003/health   # api-server-menu
curl http://localhost:8004/health   # api-server-memory
curl http://localhost:8015/health   # api-server-user（host 8015 → container 8005）

# langgraph 健康检查
curl http://localhost:8100/health   # langgraph-moii
curl http://localhost:8200/health   # langgraph-bot8p

# 数据库
docker compose exec db_postgres pg_isready
docker compose exec redis redis-cli ping
```

### 步骤五：安装 Dify 插件（必须在导入 DSL 之前）

DSL 依赖两个插件，**不装会导入失败**：

1. 打开 Dify 后台 `http://localhost` → 首次登录设置管理员账号
2. 进入 **插件市场**（左侧菜单 → 插件）
3. 搜索并安装：

| 插件 | 搜索关键词 | 用途 |
|------|----------|------|
| `langgenius/deepseek` | deepseek | DeepSeek 模型供应商 |
| `langgenius/agent` | agent | Agent 策略（ReAct + FunctionCalling） |

4. 安装完成后刷新页面确认插件状态为"已启用"

> ⚠️ 如果跳过这步直接导入 DSL，会报 `plugin not found` 错误。

### 步骤六：注册自定义工具

DSL 中的 Agent 需要调用 Mock API 工具。**必须先注册工具，再导入 DSL。**

1. 进入 **工具** → **自定义工具** → **创建自定义工具**
2. 依次导入 4 个 OpenAPI 规范：

| 序号 | 文件 | 工具名称 | 服务地址（Docker 内部） |
|------|------|---------|---------|
| ① | `api-server/apps/billing/openapi.json` | api-server-billing | `http://api-server-billing:8001` |
| ② | `api-server/apps/maintenance/openapi.json` | api-server-maintenance | `http://api-server-maintenance:8002` |
| ③ | `api-server/apps/menu/openapi.json` | api-server-menu | `http://api-server-menu:8003` |
| ④ | `api-server/apps/memory/openapi.json` | api-server-memory | `http://api-server-memory:8004` |
| ⑤ | `api-server/apps/user/openapi.json` | api-server-user | `http://api-server-user:8005` |

3. **记录每个工具的 provider_name（UUID）**，Dify 注册工具后会生成，在工具详情页可以看到

### 步骤七：替换 DSL 中的 provider_name

> ⚠️ **这是最关键的一步。** DSL 中的工具 ID 是开发环境生成的，你的环境 ID 不同，必须替换。

1. 打开 `chatflow-dsl/MOII-v7-memory.yml`
2. 搜索并替换以下 4 个 provider_name：

| DSL 中的旧 ID | 对应工具 | 替换为你的 ID |
|---------------|---------|-------------|
| `21abb783-c9d2-434d-ba63-1c74feb27eb2` | api-server-billing | （步骤六中记录的①） |
| `5c478bc9-477a-4df1-a231-6333469d07df` | api-server-maintenance | （步骤六中记录的②） |
| `2c836d3f-a444-4a45-badf-c8602f3b66b1` | api-server-menu | （步骤六中记录的③） |
| `d55ea37f-6b13-4b77-9eb0-977b86a81664` | api-server-memory | （步骤六中记录的④） |

可以用命令批量替换：
```bash
# 替换示例（把旧ID换成你的新ID）
sed -i 's/21abb783-c9d2-434d-ba63-1c74feb27eb2/你的billing工具ID/g' chatflow-dsl/MOII-v7-memory.yml
sed -i 's/5c478bc9-477a-4df1-a231-6333469d07df/你的maintenance工具ID/g' chatflow-dsl/MOII-v7-memory.yml
sed -i 's/2c836d3f-a444-4a45-badf-c8602f3b66b1/你的menu工具ID/g' chatflow-dsl/MOII-v7-memory.yml
sed -i 's/d55ea37f-6b13-4b77-9eb0-977b86a81664/你的memory工具ID/g' chatflow-dsl/MOII-v7-memory.yml
```

### 步骤八：导入 DSL 和知识库

1. **导入 Chatflow DSL：**
   - 创建新应用 → 导入 DSL
   - 选择替换好 ID 的 `chatflow-dsl/MOII-v7-memory.yml`
   - 导入后检查每个 Agent 节点的工具是否正常连接（无红色报错）

2. **导入知识库：**
   - 知识库 → 创建知识库 "游戏推荐" → 导入 `knowledge-base/game/` 下所有 .md 文件
   - 知识库 → 创建知识库 "电竞馆FAQ" → 导入 `knowledge-base/faq/` 下所有 .md 文件
   - 回到 Chatflow → 游戏知识库检索节点 → 关联 "游戏推荐" 知识库
   - FAQ知识库检索节点 → 关联 "电竞馆FAQ" 知识库

3. **配置模型：**
   - 设置 → 模型供应商 → DeepSeek → 填入 API Key
   - （可选）Ollama → 填入地址 `http://host.docker.internal:11434`

4. **获取应用 API Key：**
   - 应用概览 → API 访问 → 创建密钥
   - 将密钥填入 `.env` 的 `DIFY_API_KEY`

### 步骤九：安装 Ollama（本地模型）

> Ollama 独立于 docker-compose，需要单独安装。
> 如果暂时不用本地模型（使用云端 DeepSeek），可跳过此步。

```bash
# macOS
brew install ollama

# Linux
curl -fsSL https://ollama.com/install.sh | sh

# 启动 Ollama 服务
ollama serve

# 拉取模型（约 4GB）
ollama pull qwen2.5:7b

# 验证
curl http://localhost:11434/api/tags
```

**在 Dify 中配置 Ollama：**
1. Dify 后台 → 设置 → 模型供应商
2. 添加 Ollama → 输入地址 `http://host.docker.internal:11434`（Docker 内访问宿主机）
3. 模型名称填 `qwen2.5:7b`

### 步骤十：启动前端

```bash
cd webapp-conversation

# 安装依赖
pnpm install

# 配置环境变量
cat > .env.local << 'EOF'
NEXT_PUBLIC_APP_ID=你的Dify应用ID
NEXT_PUBLIC_API_URL=http://localhost/v1
APP_KEY=你的Dify API Key
EOF

# 启动开发服务器
pnpm dev
```

**访问前端：** `http://localhost:3001`

### 步骤十一：验证 MVP

打开 `http://localhost:3001`，测试以下场景：

| 测试 | 输入 | 预期 |
|------|------|------|
| 开场 | （打开页面） | 小八打招呼 |
| 游戏推荐 | "推荐个游戏" | 先问几人/多久，再推荐 2-3 款 |
| 点单 | "来杯可乐" | "好的，可乐6块，马上送到~" |
| 查余额 | "CARD001查余额" | 返回余额信息 |
| 报障 | "PC003蓝屏了" | 共情+报障+工单号 |
| FAQ | "通宵多少钱" | 各区域通宵价格 |
| 多轮 | 先查余额，再说"消费记录呢" | 自动复用卡号 |

---

## 官网文档对照说明

> 以下说明官网 `config.html` / `download.html` 中与实际差异的部分。

| 官网写的 | 实际情况 | 说明 |
|---------|---------|------|
| LobeChat `:3210` | webapp-conversation `:3001` | LobeChat 方案暂未完成，当前使用 webapp-conversation 直连 Dify |
| dify2openai adapter `:3000` | 暂未启用 | 适配器是给 LobeChat 等 OpenAI 兼容前端用的协议转换层，webapp-conversation 直连 Dify 不需要 |
| Ollama 在 docker-compose 里 | Ollama 独立部署 | 官网引导的 Ollama 安装教程仍然有效，只是不在 docker-compose 中管理 |
| 验证 4 个服务 | 验证 15+ 个服务 | 实际服务更多（含 api-server × 5、langgraph × 2、数据库、向量库等） |
| `.env` 只有 3-4 个变量 | `.env.example` 包含完整配置 | 按 `.env.example` 填写 |

---

## 常见问题

### docker compose up 后某个服务一直 restarting
```bash
# 查看具体报错
docker compose logs 服务名 --tail 100

# 常见原因：
# - db_postgres：数据目录权限问题 → rm -rf volumes/db_data && docker compose up -d db_postgres
# - weaviate：端口冲突 → 检查 8080 是否被占用
# - api-server-memory：数据库还没启动 → 等 db_postgres ready 后自动恢复（lifespan 里会 ensure_database + create_pool）
```

### Dify 后台打开空白
```bash
# 确认 nginx 和 web 服务正常
docker compose logs nginx --tail 20
docker compose logs web --tail 20

# 通常是首次启动数据库迁移未完成，等 1-2 分钟再刷新
```

### webapp-conversation 连不上 Dify
```bash
# 检查 .env.local 配置
# NEXT_PUBLIC_API_URL 应该是 http://localhost/v1（通过 nginx）
# APP_KEY 是 Dify 应用的 API 密钥（不带 NEXT_PUBLIC_ 前缀）
```

### Ollama 模型下载很慢
```bash
# 使用镜像加速
OLLAMA_HOST=https://ollama-mirror.example.com ollama pull qwen2.5:7b

# 或者离线导入（从有网的机器导出）
ollama cp qwen2.5:7b /path/to/export
# 目标机器
ollama import qwen2.5:7b /path/to/export
```
