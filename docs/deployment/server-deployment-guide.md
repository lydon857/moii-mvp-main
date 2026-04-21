# MOII MVP — 服务器配置与部署方案

> **版本:** v1.0 | **日期:** 2026-03-25 | **作者:** 邓晖（Tech Lead）
>
> 本文档从硬件选型、Docker 资源分配、网络架构、外部系统对接四个维度，给出电竞馆部署的完整服务器配置方案。

---

## 一、系统资源总览

### 1.1 服务清单与资源消耗估算

MOII MVP 在生产环境中需要运行以下服务。根据实际负载测算，各服务的资源消耗估算如下：

**Dify 平台核心服务（必须）：**

| 服务 | 角色 | 内存估算 | CPU 估算 | 说明 |
|------|------|---------|---------|------|
| api | Dify API 主服务 | 512MB–1GB | 1–2 核 | Gunicorn + Gevent，处理所有对话请求 |
| worker | Celery 异步任务 | 512MB–1GB | 1 核 | 数据集索引、知识库处理 |
| worker_beat | Celery 定时调度 | 128MB | 0.2 核 | 心跳进程，资源需求极低 |
| web | Dify 管理控制台 | 256MB | 0.5 核 | Next.js 前端，仅管理员使用 |
| plugin_daemon | 插件运行时 | 256MB–512MB | 0.5 核 | FunctionCalling 插件运行 |
| sandbox | 代码执行沙箱 | 256MB | 0.5 核 | 代码节点执行，受限使用 |
| nginx | 反向代理 | 64MB | 0.2 核 | 入口网关，转发流量 |
| ssrf_proxy | SSRF 防护代理 | 64MB | 0.1 核 | Squid 代理，安全隔离 |

**数据层（必须）：**

| 服务 | 角色 | 内存估算 | CPU 估算 | 磁盘 | 说明 |
|------|------|---------|---------|------|------|
| db_postgres | 主数据库 | 512MB–1GB | 1 核 | 10GB+ | Dify 全部业务数据 |
| redis | 缓存/消息队列 | 256MB | 0.5 核 | 1GB | 会话缓存、Celery Broker |
| weaviate | 向量数据库 | 512MB–1GB | 0.5 核 | 5GB+ | RAG 知识库向量检索 |

**MOII 业务服务（必须）：**

| 服务 | 角色 | 内存估算 | CPU 估算 | 说明 |
|------|------|---------|---------|------|
| api-server-billing | 8圈计费 Adapter | 128MB | 0.2 核 | FastAPI（单镜像 APP=billing），已代理 FEE_API_HOST |
| api-server-maintenance | 无盘系统 | 128MB | 0.2 核 | FastAPI（APP=maintenance），PostgreSQL |
| api-server-menu | 菜单/收银 | 128MB | 0.2 核 | FastAPI（APP=menu），PostgreSQL |
| api-server-memory | 用户记忆 | 128MB | 0.2 核 | FastAPI（APP=memory），PostgreSQL / moii DB |
| api-server-user | 用户信息 Adapter | 128MB | 0.2 核 | FastAPI（APP=user），代理 8圈 FEE_API_HOST |
| langgraph-moii | 墨一桌宠 Agent | 384MB–512MB | 0.5 核 | LangGraph（APP=moii），`:8100` |
| langgraph-bot8p | 8P 店长 Agent | 384MB–512MB | 0.5 核 | LangGraph（APP=bot8p），`:8200`，与 moii 共用镜像 |

> 注：`api-server/` 和 `langgraph-server/` 都是 monorepo 单镜像 + `APP` 环境变量多实例；共用 `core/` 或 `engine/` 模块，整体占用由实例数叠加。

**LobeChat 客户端层（计划中）：**

| 服务 | 角色 | 内存估算 | CPU 估算 | 说明 |
|------|------|---------|---------|------|
| lobechat | 前端聊天界面 | 512MB–1GB | 1 核 | Next.js SSR，面向所有用户 |
| lobechat-db | LobeChat 数据库 | 256MB | 0.5 核 | pgvector，对话持久化 |
| dify2openai | 协议适配器 | 128MB | 0.2 核 | Dify Chat API → OpenAI 兼容格式 |
| minio | 对象存储 | 256MB | 0.2 核 | 头像、上传文件 |
| casdoor | 用户认证 | 256MB | 0.3 核 | 会员卡号/手机号登录 |

**本地推理引擎（宿主机，非 Docker）：**

| 服务 | 角色 | 内存估算 | GPU 显存 | 说明 |
|------|------|---------|---------|------|
| Ollama | 本地 LLM 推理 | 6–8GB | 5–6GB | qwen2.5:7b 模型，GPU 加速 |

### 1.2 资源汇总

| 类别 | 内存 | CPU |
|------|------|-----|
| Dify 平台核心 | 约 2–4 GB | 约 4–5 核 |
| 数据层 | 约 1.5–3 GB | 约 2 核 |
| MOII 业务服务 | 约 0.4 GB | 约 0.6 核 |
| LobeChat 层 | 约 1.5–2 GB | 约 2.2 核 |
| Ollama（宿主机） | 约 6–8 GB | 视 GPU 而定 |
| 系统预留 | 约 2–3 GB | — |
| **合计** | **约 14–20 GB** | **约 9–10 核** |

---

## 二、硬件选型方案

### 2.1 分级配置方案

根据电竞馆规模和预算，给出三档配置建议：

**基础档 — 小型电竞馆（30台以下，预算紧张）**

| 项目 | 配置 | 说明 |
|------|------|------|
| CPU | Intel i5-13400 / AMD Ryzen 5 5600 | 6–10 核，足够跑全部 Docker 服务 |
| 内存 | 16GB DDR4 | Ollama 跑 qwen2.5:7b-q4 量化版，勉强够用 |
| GPU | NVIDIA RTX 3060 12GB | 12GB 显存充裕，性价比最高 |
| 存储 | 256GB NVMe SSD | 模型约 5GB + Docker 数据约 20GB + 系统 |
| 网络 | 千兆网卡 | 内网通信 |
| 预估价格 | ¥4,000–5,000 | 可用电竞馆退役高配机 |

> **限制：** 16GB 内存下并发能力有限（预计 3–5 并发），Ollama 推理时 Docker 服务可能出现内存压力。建议 MVP 验证阶段使用。

**标准档 — 中型电竞馆（30–80台，推荐）**

| 项目 | 配置 | 说明 |
|------|------|------|
| CPU | Intel i5-13600K / AMD Ryzen 7 5800X | 12–16 核 |
| 内存 | **32GB DDR4/DDR5** | Docker 服务 + Ollama 均从容运行 |
| GPU | **NVIDIA RTX 4060 8GB** 或 RTX 3060 12GB | 4060 推理速度更快，3060 显存更大 |
| 存储 | 512GB NVMe SSD | 充足空间 |
| 网络 | 千兆网卡 + 稳定外网 | 云端 fallback 需外网 |
| 操作系统 | Ubuntu 22.04 LTS Server | Docker 官方推荐 |
| 预估价格 | ¥5,500–7,000 | — |

> **推荐理由：** 32GB 内存是关键分水岭。Docker 全家桶约 8–12GB，Ollama 约 6–8GB，剩余空间用于系统缓存和突发负载。可支撑 10–15 并发用户。

**高配档 — 大型电竞馆（80台以上，或多店共享）**

| 项目 | 配置 | 说明 |
|------|------|------|
| CPU | Intel i7-13700 / AMD Ryzen 9 5900X | 16–24 核 |
| 内存 | **64GB DDR5** | 充裕空间，可升级 14b 模型 |
| GPU | **NVIDIA RTX 4060 Ti 16GB** 或 RTX 4070 12GB | 大显存，可跑 qwen2.5:14b |
| 存储 | 1TB NVMe SSD | 多模型 + 大日志 |
| 网络 | 千兆网卡 + 固定外网 | — |
| 操作系统 | Ubuntu 22.04 LTS Server | — |
| 预估价格 | ¥8,000–12,000 | — |

> **适用场景：** 高并发、未来升级 14b 模型（qwen2.5:14b 需约 10–12GB 显存 + 16GB 内存）、多店共享服务器。

### 2.2 GPU 选型深入分析

qwen2.5:7b 在不同 GPU 上的推理性能参考：

| GPU | 显存 | 推理速度（7b） | 推理速度（14b） | 价格区间 | 推荐指数 |
|-----|------|----------------|-----------------|---------|---------|
| RTX 3060 12GB | 12GB | ~30 tok/s | ~15 tok/s（勉强） | ¥1,500–2,000 | ★★★★ 性价比之王 |
| RTX 4060 8GB | 8GB | ~40 tok/s | 无法加载 | ¥2,000–2,500 | ★★★★ 速度优先 |
| RTX 4060 Ti 16GB | 16GB | ~45 tok/s | ~22 tok/s | ¥3,000–3,500 | ★★★★★ 最佳平衡 |
| RTX 4070 12GB | 12GB | ~50 tok/s | ~18 tok/s | ¥3,500–4,000 | ★★★ 性能过剩 |
| 无 GPU（纯 CPU） | — | ~3–5 tok/s | 不可用 | ¥0 | ★ 仅测试 |

> **结论：** MVP 阶段推荐 RTX 3060 12GB（性价比）或 RTX 4060 8GB（速度）。如果计划升级到 14b 模型，选 RTX 4060 Ti 16GB。

### 2.3 是否可以复用电竞馆现有服务器？

很多电竞馆已经有运行 8 圈/无盘系统的服务器，可以评估复用：

| 评估项 | 可复用条件 | 不可复用 |
|--------|-----------|---------|
| CPU | 4 代 i5 以上 | 老旧至强 E5 |
| 内存 | 可扩至 32GB | 仅 8GB 且不可扩展 |
| GPU | 有 PCIe x16 插槽可加装 | 无空余插槽 |
| 系统 | 可安装 Ubuntu 或双系统 | Windows Server 不允许改动 |
| 负载 | 当前负载低于 50% | 8 圈/无盘已满载 |

**建议：** 优先尝试在现有服务器上加装 GPU + 扩内存。如果现有服务器无法改造，则独立部署一台 MOII 专用服务器。

---

## 三、Docker 资源分配与调优

### 3.1 docker-compose 资源限制配置

生产环境中建议对关键服务设置资源限制，防止单个服务占满系统资源：

```yaml
# 在 docker-compose.yaml 各服务中添加 deploy.resources
services:
  api:
    deploy:
      resources:
        limits:
          cpus: '2.0'
          memory: 1536M
        reservations:
          cpus: '0.5'
          memory: 512M

  worker:
    deploy:
      resources:
        limits:
          cpus: '2.0'
          memory: 1536M
        reservations:
          cpus: '0.5'
          memory: 512M

  db_postgres:
    deploy:
      resources:
        limits:
          cpus: '2.0'
          memory: 1536M
        reservations:
          cpus: '0.5'
          memory: 512M

  redis:
    deploy:
      resources:
        limits:
          cpus: '1.0'
          memory: 512M
        reservations:
          memory: 128M

  weaviate:
    deploy:
      resources:
        limits:
          cpus: '1.0'
          memory: 1024M
        reservations:
          memory: 256M

  lobechat:
    deploy:
      resources:
        limits:
          cpus: '2.0'
          memory: 1536M
        reservations:
          cpus: '0.5'
          memory: 512M

  # api-server 各 app（共用镜像，APP 区分实例）
  api-server-billing:
    deploy:
      resources:
        limits: { cpus: '0.5', memory: 256M }
  api-server-maintenance:
    deploy:
      resources:
        limits: { cpus: '0.5', memory: 256M }
  api-server-menu:
    deploy:
      resources:
        limits: { cpus: '0.5', memory: 256M }
  api-server-memory:
    deploy:
      resources:
        limits: { cpus: '0.5', memory: 256M }
  api-server-user:
    deploy:
      resources:
        limits: { cpus: '0.5', memory: 256M }

  # langgraph 各 app（共用镜像 moii/langgraph-server:latest）
  langgraph-moii:
    deploy:
      resources:
        limits: { cpus: '1.0', memory: 768M }
  langgraph-bot8p:
    deploy:
      resources:
        limits: { cpus: '1.0', memory: 768M }
```

### 3.2 PostgreSQL 调优（基于 32GB 内存服务器）

当前 `.env` 中的默认值偏保守，32GB 内存场景下建议调整：

| 参数 | 当前默认 | 建议值 | 说明 |
|------|---------|--------|------|
| POSTGRES_SHARED_BUFFERS | 128MB | **512MB** | 约为分配给 PG 内存的 1/3 |
| POSTGRES_WORK_MEM | 4MB | **8MB** | 排序/哈希操作的工作内存 |
| POSTGRES_MAINTENANCE_WORK_MEM | 64MB | **128MB** | VACUUM/CREATE INDEX 操作 |
| POSTGRES_EFFECTIVE_CACHE_SIZE | 4096MB | **4096MB** | 保持不变，PG 利用系统缓存 |
| POSTGRES_MAX_CONNECTIONS | 100 | **100** | 电竞馆场景足够 |
| SQLALCHEMY_POOL_SIZE | 30 | **20** | 减少空闲连接，节省 PG 内存 |
| SQLALCHEMY_MAX_OVERFLOW | 10 | **10** | 保持不变 |

### 3.3 Dify Worker 调优

| 参数 | 当前默认 | 建议值（基础档） | 建议值（标准档） | 说明 |
|------|---------|----------------|----------------|------|
| SERVER_WORKER_AMOUNT | 1 | 1 | **2** | API 进程数，gevent 模式下 1 个 worker 已支持高并发 |
| SERVER_WORKER_CONNECTIONS | 10 | 10 | **20** | 每个 worker 的并发连接数 |
| CELERY_WORKER_AMOUNT | (空) | 1 | **2** | 异步任务处理并行度 |
| GUNICORN_TIMEOUT | 360 | 360 | 360 | SSE 长连接需要较长超时 |
| GRAPH_ENGINE_MAX_WORKERS | 10 | 5 | 10 | Chatflow 执行并行度 |

### 3.4 Ollama 服务配置（宿主机）

Ollama 运行在宿主机而非 Docker 中，配置通过环境变量控制：

```bash
# /etc/systemd/system/ollama.service.d/override.conf
[Service]
Environment="OLLAMA_HOST=0.0.0.0:11434"
Environment="OLLAMA_NUM_PARALLEL=4"       # 最大并行请求数
Environment="OLLAMA_MAX_LOADED_MODELS=1"  # 同时加载的模型数（节省显存）
Environment="OLLAMA_KEEP_ALIVE=10m"       # 模型在显存中保持时间
Environment="OLLAMA_MAX_QUEUE=20"         # 请求队列长度
```

| 参数 | 基础档 | 标准档 | 高配档 | 说明 |
|------|--------|--------|--------|------|
| OLLAMA_NUM_PARALLEL | 2 | 4 | 8 | 并行推理请求数，受限于显存 |
| OLLAMA_MAX_LOADED_MODELS | 1 | 1 | 2 | 7b 单模型即可，14b 时考虑 2 |
| OLLAMA_KEEP_ALIVE | 30m | 10m | 10m | 内存紧张时缩短 |

---

## 四、网络架构设计

### 4.1 电竞馆内网拓扑

```
                    ┌─────────────────────┐
                    │    互联网 (WAN)      │
                    │  云端 LLM fallback   │
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │    电竞馆路由器/防火墙  │
                    │   NAT + DHCP 网段    │
                    │   192.168.1.0/24     │
                    └──────────┬──────────┘
                               │
              ┌────────────────┼────────────────┐
              │                │                │
    ┌─────────▼─────┐  ┌──────▼──────┐  ┌──────▼──────┐
    │ MOII 服务器   │  │ 8圈计费服务器 │  │ 无盘服务器   │
    │ 192.168.1.10  │  │ 192.168.1.2  │  │ 192.168.1.3 │
    │               │  │              │  │             │
    │ Dify :80      │  │ 8圈系统      │  │ 万象/pubwin │
    │ LobeChat:3210 │  │ (待确认端口)  │  │ (待确认端口) │
    │ Ollama:11434  │  │              │  │             │
    │ MockAPI:8001-3│  │              │  │             │
    └───────────────┘  └──────────────┘  └─────────────┘
              ▲                ▲                ▲
              │                │                │
         ─────┴────────────────┴────────────────┴─────
                    千兆交换机 (内网)
         ─────┬────────────────┬────────────────┬─────
              │                │                │
    ┌─────────▼─────┐  ┌──────▼──────┐  ┌──────▼──────┐
    │  客户机 PC-001 │  │ 客户机 PC-002│  │ 客户机 ...  │
    │  浏览器访问     │  │             │  │             │
    │  :3210 (Chat)  │  │             │  │             │
    └───────────────┘  └─────────────┘  └─────────────┘
```

### 4.2 端口规划

**对外暴露端口（需防火墙放行，面向内网客户机）：**

| 端口 | 服务 | 访问者 | 协议 | 说明 |
|------|------|--------|------|------|
| 80 | Nginx → Dify | 管理员 | HTTP | Dify 管理控制台（建议限制 IP） |
| 3210 | LobeChat | 所有用户 | HTTP | AI 聊天界面（主入口） |

**内部服务端口（无需对外暴露）：**

| 端口 | 服务 | 通信方式 | 说明 |
|------|------|---------|------|
| 5001 | Dify API | Docker 内部网络 | API 后端 |
| 5002 | Plugin Daemon | Docker 内部网络 | 插件运行 |
| 6379 | Redis | Docker 内部网络 | 缓存 |
| 5432 | PostgreSQL | Docker 内部网络 | 数据库 |
| 8080 | Weaviate | Docker 内部网络 | 向量数据库 |
| 3128 | SSRF Proxy | Docker 内部网络 | 安全代理 |
| 8001–8003 | Mock API 服务 | Docker 内部网络 | 业务 API |
| 3000 | dify2openai | Docker 内部网络 | 协议适配 |
| 9000/9001 | MinIO | Docker 内部网络 | 对象存储 |

**宿主机端口（不暴露给 Docker 网络外）：**

| 端口 | 服务 | 说明 |
|------|------|------|
| 11434 | Ollama | 通过 host.docker.internal 连接 |

**外网出口需求（防火墙出站规则）：**

| 目标 | 端口 | 用途 | 必要性 |
|------|------|------|--------|
| api.openai.com | 443 | OpenAI fallback | 可选 |
| dashscope.aliyuncs.com | 443 | 通义千问 fallback | 可选 |
| api.deepseek.com | 443 | DeepSeek fallback | 可选 |
| marketplace.dify.ai | 443 | Dify 插件市场 | 可选 |
| ghcr.io / docker.io | 443 | Docker 镜像拉取 | 首次部署需要 |

### 4.3 Docker 网络架构

```yaml
networks:
  default:           # 主网络 — 所有服务间通信
    driver: bridge
  ssrf_proxy_network: # SSRF 隔离网络 — sandbox 只能通过 squid 代理访问外部
    driver: bridge
    internal: true    # 关键：此网络不与宿主机直连
```

**服务网络分配：**

| 网络 | 接入的服务 | 说明 |
|------|-----------|------|
| default | api, worker, web, nginx, db_postgres, redis, weaviate, api-server-*, langgraph-moii, langgraph-bot8p, lobechat, dify2openai | 所有服务互通 |
| ssrf_proxy_network | api, worker, sandbox, ssrf_proxy, plugin_daemon | 安全隔离，sandbox 不能直接访问外网 |

### 4.4 DNS 与服务发现

电竞馆环境建议避免依赖外部 DNS：

- Docker 容器间通信使用容器名（如 `http://nginx:80`），由 Docker 内置 DNS 解析
- Ollama 使用 `host.docker.internal`，Docker 自动映射到宿主机 IP
- 客户机访问使用固定 IP 地址（如 `http://192.168.1.10:3210`），不依赖 DNS
- 如有条件，在电竞馆路由器上配置一个本地域名（如 `claw.local → 192.168.1.10`）

---

## 五、外部系统对接架构

### 5.1 对接模式：Adapter 隔离层

当前 `api-server/` 已经为真实系统对接做好了准备。对接策略是：保持 Dify / LangGraph 侧的 OpenAPI Schema 不变，只改 `api-server/apps/<app>/main.py` 内部实现（`billing`/`user` 已是 Adapter 形态，通过 `core.http.call_upstream` 访问 `FEE_API_HOST`）。

```
                   Dify Chatflow / LangGraph Agent
                               │
       ┌───────────┬───────────┼───────────┬───────────┐
       │           │           │           │           │
 ┌─────▼─────┐┌────▼────┐┌─────▼─────┐┌────▼────┐┌─────▼─────┐
 │ 计费 Agent ││运维 Agent││ 点单 Agent││记忆 Agent││用户信息     │
 └─────┬─────┘└────┬────┘└─────┬─────┘└────┬────┘└─────┬─────┘
       │           │           │           │           │
 ┌─────▼─────┐┌────▼────┐┌─────▼─────┐┌────▼────┐┌─────▼─────┐
 │api-server-││api-svr- ││api-server-││api-svr- ││api-server-│
 │  billing  ││maintenan││   menu    ││  memory ││   user    │
 │  :8001    ││  :8002  ││   :8003   ││  :8004  ││:8015→8005 │
 └─────┬─────┘└────┬────┘└─────┬─────┘└────┬────┘└─────┬─────┘
       │           │           │           │           │
  ┌────▼────┐ ┌────▼────┐ ┌────▼────┐ ┌────▼────┐ ┌────▼────┐
  │ 8圈计费  │ │ 无盘系统 │ │ 收银系统 │ │ Postgres │ │ 8圈用户  │
  │(真实API) │ │(自建DB)  │ │(真实API) │ │(moii DB) │ │(真实API) │
  └─────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────┘
```

**为什么拆分为 5 个 app？** 因为真实环境中各系统的网络地址、鉴权方式、存储后端完全不同。通过 monorepo 单镜像 + `APP` 环境变量多实例，便于：
- 独立配置每个系统的连接参数（FEE_API_HOST / DB / 超时 / 重试）
- 某个 app 不可用时不影响其他 Skill
- 共用 `core/` 模块（app_factory/db/http/health/log），避免重复代码
- 可以逐个替换 Mock → 真实，不需要一次性切换

### 5.2 8圈计费系统对接

| 项目 | 当前状态 | 生产需求 |
|------|---------|---------|
| API 地址 | http://api-server-billing:8001（容器内） | 上游 `FEE_API_HOST`（待陈洪印提供真实地址） |
| 鉴权方式 | 无 | 待确认（API Key / Token / IP 白名单） |
| 数据格式 | 自定义 JSON + summary | 需适配 8 圈返回格式 |
| 网络连通 | Docker 内部 | 需确认 8圈服务器 IP 和端口 |

**Adapter 改造策略：**

```python
# api-server/apps/billing/main.py 改造示例
# 保持 OpenAPI Schema 不变，通过 core.http.call_upstream 调用真实 8 圈 API

import os
from core.http import call_upstream

FEE_API_HOST = os.getenv("FEE_API_HOST", "")

@app.get("/api/balance/{card_id}")
async def balance_query(card_id: str):
    raw = await call_upstream(
        FEE_API_HOST, "/queryBalance",
        {"card_id": card_id},
        retries=2, error_code=502,
    )

    # 转换为 Dify 期望的格式（含 summary）
    return {
        "card_id": card_id,
        "balance": raw["data"]["balance"],
        "username": raw["data"]["name"],
        "summary": f"用户{raw['data']['name']}，余额{raw['data']['balance']}元"
    }
```

### 5.3 无盘系统对接

无盘系统（万象/pubwin）的对接复杂度更高，因为不同电竞馆可能使用不同系统：

| 无盘系统 | API 可用性 | 对接方式 | 复杂度 |
|---------|-----------|---------|--------|
| 万象 OX | 有 HTTP API | 直接调用 | 低 |
| pubwin | 需确认 | SDK 或数据库直连 | 中 |
| 其他系统 | 未知 | 需逐一调研 | 高 |

**风险应对：** 如果某家电竞馆的无盘系统没有 API，可以采用降级方案：
- 方案 A：通过数据库直连读取机器状态（只读）
- 方案 B：报障只记录到 MOII 本地数据库，由网管人工处理
- 方案 C：该店暂时禁用运维 Skill

### 5.4 菜单/收银系统对接

| 场景 | 方案 | 说明 |
|------|------|------|
| 有收银系统 API | Adapter 直连 | 商品实时同步 |
| 无 API 但有数据库 | 定时同步 | 每小时从收银数据库同步商品数据到本地 |
| 纯手动管理 | 静态配置 | 电竞馆提供 Excel，导入 JSON 配置文件 |

**MVP 阶段建议：** 先用静态 JSON 配置，降低对接复杂度。

### 5.5 云端模型 Fallback 策略

```
用户请求 → Dify → Ollama (本地)
                      │
                      ├─ 成功 → 返回结果
                      │
                      └─ 失败/超时 → 云端 API (通义千问/DeepSeek)
                                        │
                                        ├─ 成功 → 返回结果
                                        │
                                        └─ 失败 → 返回友好错误提示
```

**当前 Dify 的 fallback 实现方式：** 在 Chatflow 中使用模型提供商的优先级配置。Ollama 为首选，云端 API 为备选。

**需要配置：**
- 通义千问 API Key（或 DeepSeek API Key）
- Dify 模型供应商页面添加云端模型
- 设置请求超时（建议本地 30s，超时后切云端）

---

## 六、安全加固

### 6.1 网络安全

| 措施 | 具体配置 | 优先级 |
|------|---------|--------|
| 管理端口限制 | Dify :80 仅允许管理员 IP 访问 | P0 |
| 数据库不暴露 | PostgreSQL/Redis 不映射宿主机端口 | P0 |
| SSRF 防护 | ssrf_proxy 已内置，sandbox 网络隔离 | 已配置 |
| Ollama 绑定 | 绑定 127.0.0.1 或内网 IP，不开放公网 | P0 |
| 外网出站白名单 | 仅放行云端 API 域名 + Docker Registry | P1 |

### 6.2 数据安全

| 措施 | 说明 |
|------|------|
| 数据库密码 | 修改 .env 中的默认密码（当前为 difyai123456） |
| API Key 管理 | Dify App API Key、云端模型 Key 写入 .env，不入代码库 |
| 日志脱敏 | 对话日志中的卡号等敏感信息做部分遮蔽 |
| 数据备份 | PostgreSQL 定时备份到独立存储 |

---

## 七、部署检查清单

### 7.1 部署前硬件确认

- [ ] CPU 核心数 ≥ 10
- [ ] 内存 ≥ 32GB（最低 16GB）
- [ ] NVIDIA GPU 已安装，`nvidia-smi` 正常输出
- [ ] CUDA 驱动版本 ≥ 12.0
- [ ] NVMe SSD 可用空间 ≥ 100GB
- [ ] 千兆网口连接到电竞馆交换机

### 7.2 软件环境确认

- [ ] Ubuntu 22.04 LTS 已安装
- [ ] Docker Engine ≥ 24.0
- [ ] Docker Compose ≥ 2.20
- [ ] NVIDIA Container Toolkit 已安装（GPU 容器支持）
- [ ] Ollama 已安装，`ollama serve` 正常
- [ ] `ollama pull qwen2.5:7b` 模型已下载

### 7.3 网络确认

- [ ] 服务器内网 IP 已固定（非 DHCP）
- [ ] 客户机可 ping 通服务器
- [ ] 端口 3210（LobeChat）从客户机可访问
- [ ] 端口 80（Dify）从管理员机器可访问
- [ ] 8圈计费服务器 IP 可达（若有）
- [ ] 无盘系统服务器 IP 可达（若有）
- [ ] 外网出站正常（云端 fallback 需要）

### 7.4 部署步骤

```bash
# 1. 克隆项目
git clone <repo> && cd MOII

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env：修改数据库密码、API Key 等

# 3. 启动 Ollama
ollama serve &
ollama pull qwen2.5:7b

# 4. 启动全部 Docker 服务
docker compose up -d

# 5. 验证服务状态
docker compose ps
curl http://localhost:80/api/health   # Dify API
curl http://localhost:3210            # LobeChat（配置后）

# 6. 配置 Dify
# 访问 http://<server-ip>:80
# 注册管理员账号
# 设置 → 模型供应商 → Ollama
# Base URL: http://host.docker.internal:11434
# 模型: qwen2.5:7b

# 7. 导入 Chatflow
# 上传 dify/dsl/8moii-chatflowv4.yml
```

---

## 八、监控与运维

### 8.1 基础监控（Uptime Kuma）

MVP 阶段使用 Uptime Kuma 做轻量监控，后续可升级到 Prometheus + Grafana。

```yaml
# 添加到 docker-compose.yaml
uptime-kuma:
  image: louislam/uptime-kuma:latest
  container_name: MOII-uptime-kuma
  restart: always
  ports:
    - "3001:3001"
  volumes:
    - ./volumes/uptime-kuma:/app/data
```

**监控项：**

| 监控对象 | 检查方式 | 频率 | 告警阈值 |
|---------|---------|------|---------|
| Dify API | HTTP GET /api/health | 30s | 连续 3 次失败 |
| LobeChat | HTTP GET / | 30s | 连续 3 次失败 |
| Ollama | HTTP GET /api/tags | 60s | 连续 2 次失败 |
| api-server-billing | HTTP GET /health | 60s | 连续 3 次失败 |
| api-server-maintenance | HTTP GET /health | 60s | 连续 3 次失败 |
| api-server-menu | HTTP GET /health | 60s | 连续 3 次失败 |
| api-server-memory | HTTP GET /health | 60s | 连续 3 次失败 |
| api-server-user | HTTP GET /health | 60s | 连续 3 次失败 |
| langgraph-moii | HTTP GET /health | 60s | 连续 3 次失败 |
| langgraph-bot8p | HTTP GET /health | 60s | 连续 3 次失败 |
| PostgreSQL | TCP 5432 | 30s | 连续 2 次失败 |
| Redis | TCP 6379 | 30s | 连续 2 次失败 |

### 8.2 日志管理

| 日志来源 | 位置 | 保留策略 |
|---------|------|---------|
| Docker 容器日志 | `docker logs <container>` | 配置 json-file 限制大小 |
| Dify 对话日志 | Dify 内置（数据库） | 30 天 |
| Ollama 推理日志 | systemd journal | 7 天 |
| Nginx 访问日志 | ./volumes/nginx/logs/ | 30 天 |

**Docker 日志限制（全局配置）：**

```json
// /etc/docker/daemon.json
{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "10m",
    "max-file": "3"
  }
}
```

### 8.3 常见故障排查

| 故障现象 | 可能原因 | 排查步骤 |
|---------|---------|---------|
| 对话无响应 | Ollama 挂了 | `curl localhost:11434/api/tags`，检查 systemd 状态 |
| 对话响应慢 | GPU 未启用 | `nvidia-smi` 检查 GPU 利用率 |
| 内存不足 | Docker + Ollama 超出限制 | `free -h`，考虑减少 worker 数量 |
| Dify 500 错误 | 数据库连接问题 | `docker logs api`，检查 PostgreSQL 状态 |
| api-server 调用失败 | 网络不通 | `docker exec api curl api-server-billing:8001/health` |
| 知识库搜索不准 | Weaviate 问题 | `docker logs weaviate`，检查内存 |

---

## 九、成本估算

### 9.1 硬件采购（单店）

| 配置档 | 硬件费用 | 适用场景 |
|--------|---------|---------|
| 基础档 | ¥4,000–5,000 | 小型电竞馆，MVP 验证 |
| **标准档（推荐）** | **¥5,500–7,000** | **中型电竞馆，正式运营** |
| 高配档 | ¥8,000–12,000 | 大型电竞馆 / 多店共享 |

### 9.2 运营成本（月度）

| 项目 | 费用/月 | 说明 |
|------|---------|------|
| 电费 | ¥100–200 | 24h 运行，约 200W 功耗 |
| 云端 API（可选） | ¥0–500 | 取决于 fallback 使用频率 |
| 带宽 | ¥0 | 使用电竞馆现有网络 |
| 维护 | ¥0 | 自动运行，远程维护 |

### 9.3 五店部署总预算

| 项目 | 费用 |
|------|------|
| 标准档 × 5 | ¥27,500–35,000 |
| 云端 API 预充值 | ¥1,000 |
| 备件/线材 | ¥500 |
| **合计** | **¥29,000–36,500** |

---

## 附录 A：环境变量速查（生产环境需修改项）

```bash
# ===== 必须修改 =====
SECRET_KEY=<随机生成的 64 字符>
DB_PASSWORD=<强密码>
REDIS_PASSWORD=<强密码>
INIT_PASSWORD=<Dify 管理员初始密码>

# ===== 推荐修改 =====
POSTGRES_SHARED_BUFFERS=512MB
POSTGRES_WORK_MEM=8MB
POSTGRES_MAINTENANCE_WORK_MEM=128MB
SERVER_WORKER_AMOUNT=2
SERVER_WORKER_CONNECTIONS=20
NGINX_WORKER_PROCESSES=auto
LOG_LEVEL=WARNING

# ===== 外部系统（按需配置）=====
# 8圈计费
REAL_BILLING_API_URL=http://192.168.1.2:xxxx
REAL_BILLING_API_TOKEN=<token>

# 无盘系统
REAL_DISKLESS_API_URL=http://192.168.1.3:xxxx

# 云端模型 fallback
DASHSCOPE_API_KEY=<通义千问 Key>
DEEPSEEK_API_KEY=<DeepSeek Key>
```

---

## 附录 B：cafe_config.yaml 店铺配置模板

```yaml
# 每家电竞馆独立配置，部署时填入
cafe:
  name: "XX电竞馆旗舰店"
  id: "cafe-001"

network:
  server_ip: "192.168.1.10"
  subnet: "192.168.1.0/24"

external_systems:
  billing:
    type: "MOII"              # MOII / pubwin / custom
    api_url: "http://192.168.1.2:xxxx"
    auth_type: "token"         # none / token / apikey / ip_whitelist
    auth_token: ""
  maintenance:
    type: "wanxiang"           # wanxiang / pubwin / custom
    api_url: "http://192.168.1.3:xxxx"
    auth_type: "none"
  menu:
    type: "static"             # api / database / static
    data_file: "./data/menu.json"  # static 模式下使用

model:
  primary: "qwen2.5:7b"
  fallback_enabled: false
  fallback_provider: "dashscope"  # dashscope / deepseek / openai

branding:
  logo: "./assets/logo.png"
  primary_color: "#00F5FF"
  welcome_message: "你好！我是XX电竞馆的AI助手，有什么可以帮你的？"
```
