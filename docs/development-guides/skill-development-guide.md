# MOII MVP — Skill 开发规范

> **版本:** v1.0 | **日期:** 2026-03-24 | **作者:** 邓晖

---

## 一、架构总览

### 1.1 Skill 与 Custom Tool 的关系

```
Skill（用户可感知的能力）
├── 计费查询 Skill
│   ├── Dify Agent 节点（prompt + 路由）
│   └── Custom Tool Provider: 8圈计费系统 API
│       ├── balance_query      (查余额)
│       ├── consume_records    (查消费记录)
│       └── package_query      (查套餐)
│
├── 故障报障 Skill
│   ├── Dify Agent 节点（prompt + 路由）
│   └── Custom Tool Provider: 无盘系统 API
│       ├── machine_status     (查机器状态)
│       ├── report_issue       (报障)
│       └── machine_restart    (重启)
│
├── 美食饮品 Skill
│   ├── Dify Agent 节点（prompt + 路由）
│   └── Custom Tool Provider: 菜单/商品系统 API
│       ├── product_list       (商品列表)
│       ├── hot_products       (热销商品)
│       └── create_order       (下单)
│
├── 游戏推荐 Skill
│   ├── Dify LLM 节点（不走 Agent，不调 Tool）
│   └── 数据来源: Dify Knowledge Base（游戏知识库）
│
└── 电竞馆FAQ Skill
    ├── Dify Agent 节点（prompt + 路由）
    ├── 数据来源: Dify Knowledge Base（FAQ知识库）
    └── Custom Tool Provider: 8圈计费系统 API（复用 package_query）
```

### 1.2 Custom Tool Provider 拆分原则

**一个真实业务系统 = 一个 Custom Tool Provider = `api-server/apps/<app>` 中的一个 app = 一个 OpenAPI Schema 文件。**

| Custom Tool Provider | 对接真实系统 | api-server app | 容器/端口 | OpenAPI Schema |
|---------------------|-------------|----------------|----------|----------------|
| 8圈计费系统 API | 8 圈计费系统 | api-server-billing（APP=billing） | `moii-api-billing`:8001 | `api-server/apps/billing/openapi.json` |
| 无盘系统 API | 电竞馆无盘系统 | api-server-maintenance（APP=maintenance） | `moii-api-maintenance`:8002 | `api-server/apps/maintenance/openapi.json` |
| 菜单/商品系统 API | 收银/菜单系统 | api-server-menu（APP=menu） | `moii-api-menu`:8003 | `api-server/apps/menu/openapi.json` |
| 用户记忆 API | PostgreSQL moii DB | api-server-memory（APP=memory） | `moii-api-memory`:8004 | `api-server/apps/memory/openapi.json` |
| 8圈用户信息 API | 8 圈计费系统 | api-server-user（APP=user） | `moii-api-user`:8015→8005 | `api-server/apps/user/openapi.json` |

**为什么要拆？**

- 真实环境中各业务系统的 URL、鉴权方式、运维周期都不同
- Dify Custom Tool Provider 的 `servers.url` 是 Provider 级别的，不能按 operationId 配不同地址
- 拆开后可以独立替换 Mock → Adapter → 真实 API，互不影响
- 同时通过 monorepo 单镜像 + `APP` 环境变量多实例，共享 `core/` 基础设施（app_factory/db/http/health/log），避免代码重复

### 1.3 目录结构

```
8claw/
├── api-server/                      # monorepo：单镜像 + APP 环境变量多实例
│   ├── Dockerfile                   # CMD: uvicorn apps.${APP}.main:app
│   ├── requirements.txt             # 统一依赖
│   ├── core/                        # 公共层（所有 app 复用）
│   │   ├── app_factory.py           # create_app（FastAPI + tracing + CORS）
│   │   ├── db.py                    # ensure_database + create_pool
│   │   ├── http.py                  # 单例 AsyncClient + call_upstream
│   │   ├── health.py                # add_health_endpoint
│   │   └── log.py                   # setup_logging（带 rid）
│   └── apps/
│       ├── billing/                 # 计费 Adapter（代理 FEE_API_HOST）
│       │   ├── main.py
│       │   └── openapi.json         # Dify Custom Tool 导入用
│       ├── maintenance/             # 无盘 Mock（PostgreSQL）
│       │   ├── main.py
│       │   └── openapi.json
│       ├── menu/                    # 菜单 Mock（PostgreSQL）
│       │   ├── main.py
│       │   └── openapi.json
│       ├── memory/                  # 用户记忆（PostgreSQL / moii DB）
│       │   ├── main.py
│       │   └── openapi.json
│       └── user/                    # 用户信息 Adapter（代理 FEE_API_HOST）
│           ├── main.py
│           └── openapi.json
│
├── langgraph-server/                # 同样 monorepo：moii + bot8p 共用镜像
│   ├── Dockerfile
│   ├── core/ engine/ providers/ memory/
│   └── apps/
│       ├── moii/                    # 墨一桌宠（:8100, APP=moii）
│       └── bot8p/                   # 8P 店长（:8200, APP=bot8p）
│
├── chatflow-dsl/                    # Dify Chatflow DSL
│   └── MOII-v7-memory.yml
│
├── knowledge-base/                  # 知识库
│   ├── game/*.md
│   └── faq/*.md
│
└── docker-compose.yaml              # 全部服务编排
```

---

## 二、新增 Skill 标准流程

### 2.1 流程总览

```
 Step 1          Step 2           Step 3          Step 4          Step 5
定义 API ──→ 创建 Mock ──→ 接入 Dify ──→ 配置 Agent ──→ 测试验证
  │              │               │               │               │
  │              │               │               │               │
  ▼              ▼               ▼               ▼               ▼
 确定接口      编写代码       控制台导入     编写 Prompt     自动化测试
 写 OpenAPI   Docker 部署    Custom Tool    绑定 Tool      日志验证
```

### 2.2 Step 1: 定义 API

**输入:** Skill PRD（产品需求文档）

**输出:** OpenAPI Schema 文件

**操作:**

1. 根据 PRD 确定需要哪些接口（查询类 GET、操作类 POST）
2. 按 OpenAPI 3.1.0 规范编写 Schema
3. 每个接口必须包含:
   - `operationId` — Agent 调用的唯一标识，命名用 `snake_case`
   - `summary` — 一句话描述
   - `description` — 详细描述，告诉 Agent 什么时候该调用、需要什么参数、返回什么
   - 参数的 `description` — 告诉 Agent 参数的含义和格式

**operationId 命名规范:**

```
{动词}_{名词}

查询类: balance_query, machine_status, product_list
操作类: report_issue, machine_restart, create_order
```

**OpenAPI Schema 模板:**

```json
{
  "openapi": "3.1.0",
  "info": {
    "title": "{系统名称} API",
    "description": "{系统描述}",
    "version": "v1.0.0"
  },
  "servers": [
    {
      "url": "http://api-server-{name}:{port}",
      "description": "Mock / Adapter 环境（Docker 容器内访问）"
    }
  ],
  "paths": {
    "/api/{resource}": {
      "get": {
        "operationId": "{verb}_{noun}",
        "summary": "{一句话描述}",
        "description": "{详细描述，包含参数说明和返回值说明}",
        "parameters": [...]
      }
    }
  }
}
```

### 2.3 Step 2: 在 api-server 中新增 app

**输入:** OpenAPI Schema

**输出:** 可运行的 `api-server/apps/{name}` 实例（共用镜像）

**操作:**

1. 在 `api-server/apps/` 下新建 `{name}/` 目录
2. 编写 `main.py` — 复用 `core.app_factory.create_app` / `core.db` / `core.http` / `core.health`
3. 将 `openapi.json` 放到 `apps/{name}/`（供 Dify 导入）
4. 在 `docker-compose.yaml` 中添加一个 `api-server-{name}` 服务（build 同一个镜像，`APP={name}`）
5. 构建并启动：`docker compose build api-server-{name} && docker compose up -d api-server-{name}`
6. 验证：`curl http://localhost:{port}/health`

**main.py 模板（复用 core/）:**

```python
# api-server/apps/{name}/main.py
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI

from core.app_factory import create_app
from core.health import add_health_endpoint

# 场景 A：HTTP Adapter（代理真实 API）
from core.http import call_upstream, close_client

UPSTREAM = os.getenv("UPSTREAM_HOST", "")


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_client()


app = create_app(title="{系统名称}", lifespan=lifespan)
add_health_endpoint(
    app, service="{name}",
    upstream_url=UPSTREAM, upstream_path="/ping",
)


@app.get("/api/{resource}/{{param}}", operation_id="{verb}_{noun}")
async def get_example(param: str):
    return await call_upstream(UPSTREAM, "/queryExample", {"param": param})

# 场景 B：若使用自建 DB，改为 from core.db import ensure_database, create_pool
```

**Dockerfile 不新增**：`api-server/Dockerfile` 已提供统一镜像：

```dockerfile
# api-server/Dockerfile（已有，所有 app 共用）
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app
ENV APP=billing
EXPOSE 8001 8002 8003 8004 8005
CMD ["sh", "-c", "uvicorn apps.${APP}.main:app --host 0.0.0.0 --port ${SERVER_PORT}"]
```

**docker-compose.yaml 服务定义模板:**

```yaml
  api-server-{name}:
    image: moii/api-server:latest      # 与其他 app 共用
    build:
      context: ./api-server
      dockerfile: Dockerfile
    container_name: moii-api-{name}
    restart: always
    environment:
      APP: {name}
      SERVER_PORT: "{port}"
      # 按 app 需要加 FEE_API_HOST / DB_HOST / ...
    ports:
      - "{port}:{port}"
    networks:
      - default
```

### 2.4 Step 3: 接入 Dify Custom Tool

**输入:** 运行中的 Mock API + OpenAPI Schema

**输出:** Dify 中可用的 Custom Tool Provider

**操作（在 Dify 控制台手动执行）:**

1. 打开 Dify 控制台 → 顶部菜单 "工具"
2. 点击 "自定义" → "创建自定义工具"
3. 填写名称: `{系统中文名}` (如 "8圈计费系统")
4. 粘贴 `api-server/apps/{name}/openapi.json` 的完整内容
5. 点击 "测试" 确认连通
6. 保存

> **注意:** 保存后 Dify 会为这个 Provider 生成一个 UUID（`provider_name`），这个 UUID 是环境相关的，不同 Dify 实例不同。

### 2.5 Step 4: 配置 Agent 节点

**输入:** 已注册的 Custom Tool

**输出:** 配置好的 Chatflow Agent 节点

**操作（在 Dify 控制台手动执行）:**

1. 打开 Chatflow 编辑器
2. 新建或编辑 Agent 节点
3. 在 "工具" 区域勾选该 Skill 需要的 Tool（可来自不同 Provider）
4. 编写 Agent Prompt（见下方模板）
5. 在意图分类器中添加对应分类

**Agent Prompt 编写规范:**

```markdown
你是8圈电竞馆的{角色名}。

## 职责
{一句话描述这个 Agent 负责什么}

## 业务流程
1. {第一步: 通常是查询}
2. {第二步: 展示结果，引导用户}
3. {第三步: 确认后执行操作}

## 工具使用规则
- 所有数据必须通过工具调用获取，禁止自行编造任何数据
- 如果缺少必要参数（如卡号、机器号），用自然语言询问用户，不要填充默认值
- 工具返回错误时，告知用户"系统暂时繁忙，请稍后再试或联系前台"

## 回复规范
- 用中文回复，语气友好
- 涉及金额时必须带"元"
- 不要暴露内部工具名称或 JSON 数据
```

### 2.6 Step 5: 测试验证

**输入:** 配置好的 Chatflow

**输出:** 测试报告

**操作:**

1. 在 `test-v4.py` 中新增测试用例
2. 运行单轮测试: `python3 test-v4.py`
3. 运行多轮测试: `python3 test-multiturn.py`
4. **关键:** 检查 Mock API 日志确认真实调用

```bash
# 检查各服务的请求日志
docker logs moii-api-billing     2>&1 | grep "HTTP/1.1"
docker logs moii-api-maintenance 2>&1 | grep "HTTP/1.1"
docker logs moii-api-menu        2>&1 | grep "HTTP/1.1"
docker logs moii-api-memory      2>&1 | grep "HTTP/1.1"
docker logs moii-api-user        2>&1 | grep "HTTP/1.1"
```

5. 确认每个 Agent 回复的数据都有对应的 API 请求（防止幻觉）
6. 将结果写入 `docs/exploration-results/` 目录

---

## 三、已有 Skill 清单

### 3.1 端口分配

| 端口 | 服务 | 说明 |
|------|------|------|
| 80 | Dify Web (Nginx) | Dify 控制台和 API |
| 8001 | api-server-billing | 8 圈计费 Adapter |
| 8002 | api-server-maintenance | 无盘系统 |
| 8003 | api-server-menu | 菜单/商品 |
| 8004 | api-server-memory | 用户记忆 |
| 8015→8005 | api-server-user | 8 圈用户信息 Adapter |
| 8100 | langgraph-moii | 墨一桌宠 Agent |
| 8200 | langgraph-bot8p | 8P 店长 Agent |

### 3.2 operationId 总表

| operationId | Provider | HTTP 方法 | 路径 | 说明 |
|-------------|----------|-----------|------|------|
| `balance_query` | billing | GET | `/api/balance/{card_id}` | 查余额 |
| `consume_records` | billing | GET | `/api/consume/{card_id}` | 查消费记录 |
| `package_query` | billing | GET | `/api/package/{card_id}` | 查套餐 |
| `machine_status` | maintenance | GET | `/api/machine/{machine_id}` | 查机器状态 |
| `report_issue` | maintenance | POST | `/api/machine/{machine_id}/report` | 报障 |
| `machine_restart` | maintenance | POST | `/api/machine/{machine_id}/restart` | 重启 |
| `product_list` | menu | GET | `/api/products` | 商品列表 |
| `hot_products` | menu | GET | `/api/products/hot` | 热销商品 |
| `create_order` | menu | POST | `/api/orders` | 下单点餐 |

### 3.3 Skill ↔ Agent ↔ Tool 映射

| Skill | 意图分类 ID | Agent 节点 | 使用的 Tool |
|-------|------------|-----------|-------------|
| 计费查询 | `cls_billing` | 计费 Agent | `balance_query`, `consume_records`, `package_query` |
| 故障报障 | `cls_fault` | 运维 Agent | `machine_status`, `report_issue`, `machine_restart` |
| 美食饮品 | `cls_food` | 点单 Agent | `product_list`, `hot_products`, `create_order` |
| 游戏推荐 | `cls_game` | LLM 节点 | 无（走知识库） |
| 电竞馆 FAQ | `cls_faq` | FAQ Agent | `package_query`（复用计费 Provider） |

---

## 四、Mock → Adapter → 真实 API 演进路径

每个 `api-server/apps/<app>` 可按以下路径演进（billing / user 已是 Phase 2）：

```
Phase 1                Phase 2 (当前 billing/user)   Phase 3
Mock 硬编码返回   →   Adapter（call_upstream）   →  直连真实 API
同一 api-server app，只改 main.py 内部实现             OpenAPI servers.url 换地址
例：api-server-billing  api-server-billing → FEE_API   servers.url = 8圈真实域名
    :8001                :8001                          :8001（app 不变）
```

### 4.1 Mock → Adapter 演进示例

```python
# === Phase 1: Mock（当前） ===
@app.get("/api/balance/{card_id}")
def get_balance(card_id: str):
    return {"balance": 50.5, "username": "测试用户", "card_id": card_id}


# === Phase 2: Adapter（真实 API 到手后） ===
import httpx

REAL_API_BASE = os.getenv("BILLING_API_BASE", "https://api.8quan.com/v1")
REAL_API_TOKEN = os.getenv("BILLING_API_TOKEN", "")

@app.get("/api/balance/{card_id}")
async def get_balance(card_id: str):
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{REAL_API_BASE}/member/balance",
            params={"memberCardNo": card_id},
            headers={"Authorization": f"Bearer {REAL_API_TOKEN}"},
        )
        data = resp.json()
        # 字段映射: 真实 API → Dify Agent 期望的格式
        return {
            "balance": data["accountBalance"],
            "username": data["memberName"],
            "card_id": card_id,
        }
```

**关键原则:** OpenAPI Schema 的 `operationId` 和响应格式保持不变，Agent prompt 和 Chatflow DSL 不需要任何修改。变化只发生在 Mock API 的内部实现。

---

## 五、已知问题与约束

### 5.1 provider_name UUID 问题

DSL 中的 `provider_name` 是 Dify 自动生成的 UUID，不同环境不同：

```yaml
provider_name: 9a73eb8a-89f6-43a4-a9f3-5cfdd709c7ac  # 仅在当前 Dify 实例有效
```

**影响:** DSL 不能直接跨环境导入使用。导入新环境后需要：
1. 先手动创建 3 个 Custom Tool Provider
2. 再导入 DSL
3. 手动修复 Agent 节点中的 Tool 绑定

### 5.2 Agent 幻觉问题

多轮对话测试发现，点单 Agent 在未调用 Tool 的情况下编造了价格数据（详见 `docs/exploration-results/multiturn-context.md`）。

**必须在 Agent prompt 中加入:**

```
所有商品名称和价格必须通过工具调用获取，禁止自行编造。
如果工具调用失败，告知用户"系统暂时繁忙"，不要猜测数据。
```

### 5.3 点单业务流程

点单 Agent 应遵循引导式对话流程:

```
用户: 有什么吃的？
助手: [调用 product_list] 我们有可乐6元、泡面8元...
用户: 来份泡面
助手: 好的，泡面8元。需要帮你下单吗？请提供你的会员卡号。
用户: CARD001
助手: [调用 create_order] 下单成功！订单号 ORD001001，泡面8元，稍后送到您座位。
```

---

## 六、团队分工

| 步骤 | 负责人 | 说明 |
|------|--------|------|
| Step 1-2: API 定义 + Mock 开发 | 邓晖 | 代码开发 |
| Step 3-4: Dify 接入 + Agent 配置 | 陈洪印 | 控制台操作 + Prompt 调优 |
| Step 5: 测试验证 | 邓晖 + 陈洪印 | 自动化测试 + 日志验证 |
| 知识库维护 | 陈洪印 | 游戏 KB + FAQ KB |
