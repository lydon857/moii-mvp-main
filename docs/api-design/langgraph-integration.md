# LangGraph Server 接入文档

> **场景**：桌宠 / 机器人 / QQ Adapter / Dify / 管理端后台 等所有对 `langgraph-server` 的接入方。
> **服务地址**：`http://<host>:8100`（默认端口 8100，Docker Compose service name: `langgraph-server`）
> **版本**：v0.1.0（对应分支 `feature/issue-50-unresolved`，2026-04-16）
> **前置**：本服务是墨一（MOII）场所侧主 AI 入口，承担意图路由、多 Agent 编排、记忆、工具调用。

---

## 一、快速开始

### 1.1 认证

除 `/health`（永远放行）和开发环境的 `/docs`、`/openapi.json` 外，**所有接口**必须带 Bearer Token：

```http
Authorization: Bearer <LANGGRAPH_API_TOKEN>
```

Token 在服务端 `.env` 的 `LANGGRAPH_API_TOKEN` 里设置。生产启动若未设置会直接拒启；开发环境留空仅打警告。

### 1.2 速率限制

- 窗口：60 秒
- 默认上限：每 IP 每分钟 30 次（`RATE_LIMIT_MAX` 可调）
- 客户端 IP 识别顺序：`X-Real-IP` > `X-Forwarded-For`（取第一个）> socket peer
- 超限返回 `429` + `{"error": "请求太频繁，请稍后再试"}`

### 1.3 CORS

默认允许 `http://localhost:3001` 和 `http://localhost`（`CORS_ORIGINS` 可多值，逗号分隔）。
允许方法：`GET / POST / OPTIONS`；允许 header：`Authorization, Content-Type`。

### 1.4 全链路追踪

每次请求服务端自动生成 `rid`（request id），通过 `X-Request-ID` header 返回。
调用方也可手动传入 `X-Request-ID` 或在 `body.conversation_id` 里指定，服务端会沿用（优先级：body > header > 自动生成）。
所有日志都带 `rid=` 字段，排障时先问调用方拿这个。

---

## 二、核心对话接口

### 2.1 `POST /v1/chat-messages` — Dify 兼容主入口

最常用的端点。`webapp-conversation` 和所有 Dify 前端都是直接打这个接口，请求格式与官方 Dify 完全一致。

**请求体**：

```json
{
  "query": "充100送多少",
  "conversation_id": "conv_abc123",
  "user": "u_paper_001",
  "response_mode": "streaming",
  "inputs": {
    "paper_id": "card_5009992233_001",
    "site_id": "5009992233",
    "machine_id": "PC003",
    "input_modality": "text"
  }
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | string | ✅ | 用户消息原文 |
| `conversation_id` | string | ❌ | 会话 ID，推荐调用方自己维护；留空服务端会生成 |
| `user` | string | ❌ | 用户外部标识（Dify 约定字段） |
| `response_mode` | string | ❌ | `streaming`（默认）/ `blocking` |
| `inputs.paper_id` | string | ❌ | 会员卡号（8 圈真实业务主键，**不是** `user_id`） |
| `inputs.site_id` | string | ❌ | 门店 ID，**强烈推荐传**，多店隔离硬约束 |
| `inputs.machine_id` | string | ❌ | 机器号（故障排查/游戏推荐用） |
| `inputs.input_modality` | string | ❌ | `text` / `voice`，`voice` 时回复自动压缩 ≤80 字首句 |

> **命名约定**：仓内统一 `paper_id` / `site_id`（不是 `user_id` / `store_id`），参见 commit `389e000`。

**响应（streaming）**：Server-Sent Events，`Content-Type: text/event-stream`。每个事件形如：

```
data: {"event":"message","answer":"充","conversation_id":"conv_abc123"}

data: {"event":"message","answer":"100","conversation_id":"conv_abc123"}

data: {"event":"message_end","metadata":{"usage":{"total_tokens":42}}}
```

直到收到 `event: message_end` 或连接关闭。

**响应（blocking）**：

```json
{
  "answer": "充100送20，划算吧！",
  "conversation_id": "conv_abc123",
  "created_at": 1744800000
}
```

### 2.2 `POST /v1/agent/chat` — Dify Function Calling 模式

给 Dify Agent 在 Function Calling 里调用用的短路径，永远 blocking：

```json
{
  "query": "查余额",
  "conversation_id": "rid_abc123"
}
```

返回：

```json
{
  "answer": "您的余额是 38 元",
  "trace_id": "rid_abc123"
}
```

---

## 三、会话 / 记忆接口

### 3.1 `POST /v1/session/{conversation_id}/flush` — 触发记忆提炼

会话结束（或用户主动结束/超时）时调用，从对话消息中抽取事实 upsert 到 `memory_facts`。

```json
{
  "paper_id": "card_5009992233_001",
  "session_id": 42,
  "site_id": "5009992233"
}
```

- `paper_id` 必填
- `site_id` 可选，不传则服务端从 `user_sessions.store_id` 查
- 返回 `{"facts_saved": N, "merged": M, ...}`

### 3.2 `POST /v1/session/{session_id}/learn` — 旧版画像学习（兼容保留）

新接入方**不要用**，用 3.1 替代。保留仅为 v7 旧 adapter 兼容。

### 3.3 `GET /v1/session/{session_id}/history` — 会话历史

```
GET /v1/session/42/history
Authorization: Bearer ...
```

返回：

```json
{
  "session_id": 42,
  "messages": [
    {"role": "human", "content": "...", "created_at": "..."},
    {"role": "ai", "content": "...", "tools_called": ["food.list"]}
  ],
  "count": 2
}
```

---

## 四、MCP 接入（机器人 / 桌宠 / 第三方 Agent）

两套实现，按客户端选：

### 4.1 标准 MCP SSE 协议（推荐 — Dify 原生 MCP 客户端走这个）

- **第一步**：`GET /sse`，服务端返回一条 `event: endpoint` 事件，告知 JSON-RPC 端点：
  ```
  event: endpoint
  data: /messages?session_id=<uuid>
  ```
- **第二步**：`POST /messages?session_id=<uuid>` 发 JSON-RPC 2.0：
  - `initialize` → 返回 `{protocolVersion, capabilities, serverInfo}`
  - `notifications/initialized` → 无响应
  - `tools/list` → 返回工具列表（见下）
  - `tools/call` → 执行工具，结果通过 SSE 流推回
  - `ping` → 空对象

### 4.2 REST 风格 MCP（简化版，适合自研客户端）

- `GET /mcp/tools` 或 `POST /mcp/tools/list` — 拉工具清单
- `POST /mcp/tools/call` — 同步执行工具

```json
POST /mcp/tools/call
{
  "name": "multi_agent_run",
  "arguments": {
    "query": "查余额再推荐个游戏",
    "paper_id": "card_5009992233_001",
    "site_id": "5009992233",
    "machine_id": "PC003"
  }
}
```

返回：

```json
{
  "content": [{"type": "text", "text": "您余额 38 元；推荐 CS2，适合您偏好的 FPS"}],
  "isError": false
}
```

### 4.3 目前暴露的 MCP 工具

| 工具 | 用途 | 入参 |
|---|---|---|
| `multi_agent_run` | 全能编排。意图路由 + 多 Agent 并行 + 融合回复 | `query` (必), `paper_id`, `machine_id`, `site_id`, `user_memory` |
| `smart_route` | 只做意图分析（替代 Dify question-classifier） | `query` (必) |

新工具请通过 `docs/api-design/` 提 PR 先定 schema。

### 4.4 鉴权

MCP 端点走**同一条** `Authorization: Bearer` 中间件，与 `/v1/*` 共用 token。
若要独立 token 给机器人用（避免前端 token 泄露影响 MCP），可在 `.env` 里设 `MCP_ROBOT_TOKEN`（规划中，当前版本未分离）。

---

## 五、Issue #50 管理端 — 未解决问题

覆盖「Agent 答不上来 → 自动落库 → 人工处理 → 灌 FAQ」闭环。

### 5.1 `GET /admin/unresolved` — 列表

```
GET /admin/unresolved?site_id=5009992233&status=pending&limit=50&offset=0
Authorization: Bearer ...
```

| 参数 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `site_id` | ✅ | — | 多店隔离硬约束，缺失返回 400 |
| `status` | ❌ | `pending` | `pending` / `resolved` / `ignored` / `all` |
| `limit` | ❌ | 50 | 1~200 |
| `offset` | ❌ | 0 | 分页 |

返回：

```json
{
  "items": [
    {
      "id": 123,
      "paper_id": "card_xxx",
      "site_id": "5009992233",
      "conversation_id": "conv_xxx",
      "question": "你们家的无盘延迟多少毫秒",
      "intent": "faq",
      "agent_name": "faq",
      "trigger_reason": "dont_know_phrase",
      "agent_response": "抱歉我不太清楚...",
      "status": "pending",
      "synced_to_platform": false,
      "created_at": "2026-04-16T08:00:00+08:00"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0
}
```

`trigger_reason` 四种：`out_of_scope` / `empty_answer` / `tools_all_failed` / `dont_know_phrase`。

### 5.2 `POST /admin/unresolved/{id}/resolve` — 标记已处理

```json
{
  "resolved_answer": "营业到凌晨2点",
  "resolved_by": "邓晖"
}
```

`resolved_answer` 可回填到 FAQ 知识库，`resolved_by` 用于审计。返回 `{id, status, resolved_at}`。

### 5.3 `POST /admin/unresolved/{id}/ignore` — 忽略

无请求体。返回 `{id, status: "ignored"}`。

---

## 六、运维接口

| 接口 | 用途 | 认证 |
|---|---|---|
| `GET /health` | 健康检查 | ❌ 免认证 |
| `GET /v1/graph` | 图结构（节点列表） | ❌ 免认证，**仅开发环境**（生产 404） |
| `GET /docs` | Swagger UI | ❌ 免认证，**仅开发环境** |
| `GET /openapi.json` | OpenAPI schema | ❌ 免认证，**仅开发环境** |

生产环境（`DEPLOY_ENV=PRODUCTION`）会硬关掉 `/docs`、`/openapi.json`、`/v1/graph`。

---

## 七、语音接口（PR #59 合入后生效）

> **状态**：实现在 `feature/voice-proxy` 分支（PR #59，commit `925b9ba`），待合入 `feature/ai-enhance-v2`。

- `POST /v1/audio/transcribe` — 音频 → 文本（dev: 本地 Whisper；prod: 阿里云 ASR，等凭证）
- `POST /v1/audio/synthesize` — 文本 → 音频（Edge-TTS 生产可用；Redis 缓存同词同 voice 复用）

详见 `docs/api-design/voice_proxy_api.md`（PR #59 自带），桌宠/机器人端参考 `docs/architecture/robot_voice_integration.md`。

---

## 八、错误码约定

| HTTP | 场景 | body |
|---|---|---|
| 200 | 正常 | 见各接口 |
| 400 | 参数校验失败 | `{"error": "site_id 必填"}` |
| 401 | 未认证 / token 错 | `{"error": "Unauthorized"}` |
| 404 | 资源不存在（如 #50 `uq_id` 不存在） | `{"error": "not found"}` |
| 429 | 速率限制 | `{"error": "请求太频繁，请稍后再试"}` |
| 500 | 内部错误 | `{"error": "内部错误，请稍后重试"}` |

流式接口出错时通过 SSE `event: error` 推送，HTTP 状态仍是 200。

---

## 九、调用示例

### 9.1 curl（blocking 最短例子）

```bash
curl -sS -X POST http://localhost:8100/v1/chat-messages \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "充100送多少",
    "conversation_id": "demo_001",
    "response_mode": "blocking",
    "inputs": {"paper_id":"card_001","site_id":"5009992233"}
  }' | jq .
```

### 9.2 Python 异步（推荐 httpx）

```python
import httpx, os, asyncio

async def chat(query: str, paper_id: str, site_id: str) -> str:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(
            "http://localhost:8100/v1/chat-messages",
            headers={"Authorization": f"Bearer {os.environ['LANGGRAPH_API_TOKEN']}"},
            json={
                "query": query,
                "conversation_id": f"py_{paper_id}",
                "response_mode": "blocking",
                "inputs": {"paper_id": paper_id, "site_id": site_id},
            },
        )
        r.raise_for_status()
        return r.json()["answer"]

print(asyncio.run(chat("充100送多少", "card_001", "5009992233")))
```

### 9.3 Python SSE 流式

```python
import httpx, json, os

with httpx.stream(
    "POST", "http://localhost:8100/v1/chat-messages",
    headers={"Authorization": f"Bearer {os.environ['LANGGRAPH_API_TOKEN']}"},
    json={"query": "帮我推荐个游戏", "response_mode": "streaming",
          "inputs": {"paper_id": "card_001", "site_id": "5009992233"}},
    timeout=None,
) as r:
    for line in r.iter_lines():
        if line.startswith("data: "):
            evt = json.loads(line[6:])
            if evt.get("event") == "message":
                print(evt["answer"], end="", flush=True)
```

### 9.4 MCP SSE（Python 参考）

生产客户端建议直接用 `mcp` 官方 SDK；自研最小实现：

```python
import httpx, json, uuid

# 1. 拿 endpoint
with httpx.stream("GET", "http://localhost:8100/sse",
                  headers={"Authorization": f"Bearer {TOKEN}"}) as sse:
    endpoint = None
    for line in sse.iter_lines():
        if line.startswith("data: /messages"):
            endpoint = line[6:]
            break
    # 2. initialize
    session_id = endpoint.split("session_id=")[-1]
    httpx.post(f"http://localhost:8100{endpoint}",
               headers={"Authorization": f"Bearer {TOKEN}"},
               json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                     "params": {"protocolVersion": "2024-11-05"}})
    # 3. 继续读 sse 拿结果...
```

---

## 十、常见坑

| 坑 | 排查 |
|---|---|
| 所有接口 401 | `LANGGRAPH_API_TOKEN` 是否配在 `.env` 并重启容器；header 拼写大小写 |
| 流式接收不到事件 | nginx / 代理层是否关了 buffer（`proxy_buffering off`） |
| 多店数据串了 | `inputs.site_id` 必传，记忆/unresolved 表都以 `site_id` 隔离 |
| `paper_id` 误写成 `user_id` | 仓内已统一 `paper_id`，旧字段已全部重构（commit `389e000`） |
| MCP session 找不到 | SSE 断连后 session_id 失效，必须重新 `GET /sse` 拿新 id |
| `/admin/unresolved` 返回 400 | `site_id` query 参数漏了 |
| 开发环境能跑生产跑不起来 | `DEPLOY_ENV=PRODUCTION` 时强制要求 token，且关 `/docs` |

---

## 十一、相关文档

| 主题 | 路径 |
|---|---|
| 架构优化（缓存/预热/性能） | `docs/architecture/langgraph-optimization.md` |
| Dify 与 LangGraph 集成背景 | `docs/exploration-results/dify-langgraph-integration.md` |
| Issue #50 设计 | `docs/project-management/issue_50_agent_integration.md` |
| Issue #50 E2E 方案 | `docs/testing/issue_50_e2e_plan.md` |
| 记忆系统 E2E | `docs/testing/memory_e2e_plan.md` |
| STT/TTS 决策 | `docs/product-design/stt_tts_现状与决策_2026-04-14.md` |
| 语音 API（PR #59） | `docs/api-design/voice_proxy_api.md` |
| 机器人语音接入（PR #59） | `docs/architecture/robot_voice_integration.md` |
