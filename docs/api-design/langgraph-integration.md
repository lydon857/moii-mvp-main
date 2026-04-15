# LangGraph Server 接入文档

> **场景**：桌宠 / 机器人 / QQ Adapter / Dify / 管理端后台 等所有对 `langgraph-server` 的接入方。
> **服务地址**：`http://<host>:8100`（默认端口 8100，Docker Compose service name: `langgraph-server`）
> **版本**：v0.2.0（对应分支 `feature/api-cleanup`，2026-04-16；本轮清理 12 项接口规范）
> **前置**：本服务是墨一（MOII）场所侧主 AI 入口，承担意图路由、多 Agent 编排、记忆、工具调用。

---

## 变更摘要（v0.1 → v0.2）

1. **MCP 工具 schema 统一**：SSE 与 REST 两套路由共用同一份 `MCP_TOOLS`；`multi_agent_run` 完整声明 `paper_id` / `machine_id` / `site_id` / `user_memory`（原 SSE 只声明 `query`，Dify 原生 MCP 客户端会吞字段）。
2. **site_id 缺失埋点**：`/v1/chat-messages`、MCP `multi_agent_run` 在 `site_id` 为空时只打 `warning` + Prometheus 计数（`langgraph_missing_site_id_total`），W4 起可按指标决定是否升级为 400。
3. **`/v1/agent/chat` 标记 deprecated**：响应带 `Deprecation: true` / `Sunset: Sat, 16 May 2026 00:00:00 GMT` / `Link: </v1/chat-messages>; rel="successor-version"`。新接入方改用 `POST /v1/chat-messages`，旧调用方（`test_100_cases.py`、Dify openapi-tool）保持兼容到 5/16。
4. **Flush 路径规范化**：新规范路径 `POST /v1/conversation/{conversation_id}/flush`；旧路径 `POST /v1/session/{conversation_id}/flush` 保留为 deprecated 别名（同样带 `Sunset` header）。
5. **`/v1/session/{id}/learn` 标记 deprecated**：v7 旧 adapter 兼容用，未来用 3.1 的 flush 替代。
6. **Token 按路径前缀分离**：`ADMIN_API_TOKEN` / `MCP_ROBOT_TOKEN` / `METRICS_TOKEN` 三个可独立配置；未配置时全部回落到 `LANGGRAPH_API_TOKEN`（旧部署零变更）。
7. **Rate limit 分桶**：`chat` / `admin` / `mcp` / `default` 四桶独立配额，可通过 `RATE_LIMIT_CHAT` / `RATE_LIMIT_ADMIN` / `RATE_LIMIT_MCP` / `RATE_LIMIT_MAX` 调。
8. **Prometheus 指标端点**：`GET /metrics`（走 `METRICS_TOKEN`，未设则免认证）。
9. **`/admin/unresolved` 批量操作**：`POST /admin/unresolved/bulk_resolve` / `bulk_ignore`，一次最多 200 条。
10. **`/v1/session/{id}/history` 支持分页**：新增 `limit` / `offset`。
11. **`/admin/graph`**：生产可用的图结构端点（走 admin token）；旧 `/v1/graph` 仍保留但仅 dev 且 deprecated。
12. **接入文档同步刷新**：本文件。

---

## 一、快速开始

### 1.1 认证

除 `/health`（永远放行）和开发环境的 `/docs`、`/openapi.json` 外，**所有接口**必须带 Bearer Token：

```http
Authorization: Bearer <TOKEN>
```

**Token 按路径前缀分桶**（建议分不同 token，防止一个泄漏影响全部）：

| 路径前缀 | 使用的环境变量 | 用途 |
|---|---|---|
| `/admin/*` | `ADMIN_API_TOKEN` | 管理端后台 |
| `/mcp/*`, `/sse`, `/messages` | `MCP_ROBOT_TOKEN` | 机器人 / 桌宠 / 第三方 MCP 客户端 |
| `/metrics` | `METRICS_TOKEN`（可空） | Prometheus scrape |
| 其余（`/v1/*`） | `LANGGRAPH_API_TOKEN` | 前端 / Dify / 常规业务 |

**回落规则**：`ADMIN_API_TOKEN` / `MCP_ROBOT_TOKEN` 任一未设置时，回落到 `LANGGRAPH_API_TOKEN`；`METRICS_TOKEN` 未设置则 `/metrics` 免认证。生产环境 `LANGGRAPH_API_TOKEN` 必须显式配置，否则拒启。

### 1.2 速率限制

- 窗口：60 秒
- **按路径前缀分桶**独立计数：

| 桶 | 匹配路径 | 环境变量 | 默认值 |
|---|---|---|---|
| `chat` | `/v1/chat-messages` / `/v1/agent/chat` / `/v1/conversation/*` / `/v1/session/*` | `RATE_LIMIT_CHAT` | 30 |
| `admin` | `/admin/*` | `RATE_LIMIT_ADMIN` | 120 |
| `mcp` | `/mcp/*` / `/sse` / `/messages` | `RATE_LIMIT_MCP` | 60 |
| `default` | 其他 | `RATE_LIMIT_MAX` | 30 |

- 客户端 IP 识别顺序：`X-Real-IP` > `X-Forwarded-For`（取第一个）> socket peer
- 超限返回 `429` + `{"error": "请求太频繁，请稍后再试"}`

### 1.3 CORS

默认允许 `http://localhost:3001` 和 `http://localhost`（`CORS_ORIGINS` 可多值，逗号分隔）。
允许方法：`GET / POST / OPTIONS`；允许 header：`Authorization, Content-Type`。

### 1.4 全链路追踪

每次请求服务端自动生成 `rid`（request id），通过 `X-Request-ID` header 返回。
调用方也可手动传入 `X-Request-ID` 或在 `body.conversation_id` 里指定，服务端会沿用（优先级：body > header > 自动生成）。
所有日志都带 `rid=` 字段，排障时先问调用方拿这个。

### 1.5 Deprecation / Sunset 约定

遵循 RFC 8594 + draft-ietf-httpapi-deprecation-header。对已标 deprecated 的端点，响应会带：

```
Deprecation: true
Sunset: Sat, 16 May 2026 00:00:00 GMT
Link: </v1/chat-messages>; rel="successor-version"
```

调用方监控 `Deprecation: true` 日志并迁移到 `Link` 指向的新端点即可，Sunset 日期之后端点下线（返回 410）。

---

## 二、核心对话接口

### 2.1 `POST /v1/chat-messages` — Dify 兼容主入口（推荐）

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
| `inputs.site_id` | string | ⚠️ | 门店 ID，**强烈推荐传**，多店隔离硬约束；缺失只打 warning + 埋点（`langgraph_missing_site_id_total`），W4 起可能升级为 400 |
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

### 2.2 `POST /v1/agent/chat` — Dify Function Calling 模式（已弃用）

> **Deprecated**：`Sunset: 2026-05-16`。新接入方请用 2.1 `/v1/chat-messages`（blocking 模式）。现有调用方（`test_100_cases.py`、Dify openapi-tool.json）保持兼容到 Sunset。

请求：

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

### 3.1 `POST /v1/conversation/{conversation_id}/flush` — 触发记忆提炼（新规范路径）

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

> **旧路径** `POST /v1/session/{conversation_id}/flush` 保留为 deprecated 别名（带 `Sunset: 2026-05-16` 和 `Link` 指向新路径），行为完全一致。新接入方直接用新路径。

### 3.2 `POST /v1/session/{session_id}/learn` — 旧版画像学习（已弃用）

> **Deprecated**：`Sunset: 2026-05-16`。新接入方用 3.1 替代。保留仅为 v7 旧 adapter 兼容。

### 3.3 `GET /v1/session/{session_id}/history` — 会话历史（支持分页）

```
GET /v1/session/42/history?limit=50&offset=0
Authorization: Bearer ...
```

| 参数 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `limit` | ❌ | 50 | 1~200 |
| `offset` | ❌ | 0 | 分页偏移 |

返回：

```json
{
  "session_id": 42,
  "messages": [
    {"role": "human", "content": "...", "created_at": "..."},
    {"role": "ai", "content": "...", "tools_called": ["food.list"]}
  ],
  "count": 2,
  "limit": 50,
  "offset": 0
}
```

---

## 四、MCP 接入（机器人 / 桌宠 / 第三方 Agent）

两套实现，按客户端选。**自本版本起两套共用同一份工具 schema（`mcp_tools_schema.py`），不再漂移。**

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
    "machine_id": "PC003",
    "user_memory": ""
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

> **历史注意**：v0.1 的 SSE 版 `multi_agent_run` 只声明 `query`，导致 Dify MCP 客户端不会传 `paper_id`/`site_id`/`machine_id`，已在 v0.2 修正。

新工具请通过 `docs/api-design/` 提 PR 先定 schema，再同步改 `mcp_tools_schema.py`。

### 4.4 鉴权

MCP 端点独立 token：`MCP_ROBOT_TOKEN`（未配置则回落 `LANGGRAPH_API_TOKEN`）。
与 `/v1/*` 的 token 分离后，机器人 token 泄露不会影响前端流量，反之亦然。

---

## 五、Issue #50 管理端 — 未解决问题

覆盖「Agent 答不上来 → 自动落库 → 人工处理 → 灌 FAQ」闭环。

**鉴权**：全部 `/admin/*` 走 `ADMIN_API_TOKEN`（未配则回落 `LANGGRAPH_API_TOKEN`）。
**速率**：`admin` 桶，默认 120 次/分钟/IP，`RATE_LIMIT_ADMIN` 可调。

### 5.1 `GET /admin/unresolved` — 列表

```
GET /admin/unresolved?site_id=5009992233&status=pending&limit=50&offset=0
Authorization: Bearer <ADMIN_API_TOKEN>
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

### 5.2 `POST /admin/unresolved/{id}/resolve` — 单条标记已处理

```json
{
  "resolved_answer": "营业到凌晨2点",
  "resolved_by": "邓晖"
}
```

`resolved_answer` 可回填到 FAQ 知识库，`resolved_by` 用于审计。返回 `{id, status, resolved_at}`。

### 5.3 `POST /admin/unresolved/{id}/ignore` — 单条忽略

无请求体。返回 `{id, status: "ignored"}`。

### 5.4 `POST /admin/unresolved/bulk_resolve` — 批量标记已处理

```json
{
  "ids": [123, 124, 125],
  "resolved_by": "邓晖",
  "resolved_answer": "统一回复"
}
```

- `ids` 必填，1~200 条
- `resolved_answer` 可选（批量场景下多为空，仅批量关单）
- 返回：

```json
{
  "updated": 2,
  "updated_ids": [123, 124],
  "not_found_ids": [125]
}
```

SQL 层用 `WHERE id = ANY($1::bigint[])` 单语句 UPDATE，一次性返回命中与未命中。

### 5.5 `POST /admin/unresolved/bulk_ignore` — 批量忽略

```json
{"ids": [123, 124]}
```

返回结构同 5.4。

---

## 六、运维接口

| 接口 | 用途 | 认证 |
|---|---|---|
| `GET /health` | 健康检查 | ❌ 免认证 |
| `GET /metrics` | Prometheus 指标（`langgraph_missing_site_id_total` / `langgraph_deprecated_hit_total` / 默认 HTTP 指标） | `METRICS_TOKEN`（未设则免认证） |
| `GET /admin/graph` | 图结构（节点列表），生产可用 | `ADMIN_API_TOKEN` |
| `GET /v1/graph` | 图结构（已弃用） | ❌，**仅开发环境**，生产 404 |
| `GET /docs` | Swagger UI | ❌，**仅开发环境** |
| `GET /openapi.json` | OpenAPI schema | ❌，**仅开发环境** |

生产环境（`DEPLOY_ENV=PRODUCTION`）会硬关掉 `/docs`、`/openapi.json`、`/v1/graph`。`/admin/graph` 生产可用，取代旧的 `/v1/graph`。

### 6.1 关键 Prometheus 指标

| 指标 | 类型 | 标签 | 含义 |
|---|---|---|---|
| `langgraph_missing_site_id_total` | counter | `endpoint` | 某入口收到的请求中 `site_id` 为空的次数；`endpoint` 取值：`chat_messages` / `mcp_multi_agent_run` |
| `langgraph_deprecated_hit_total` | counter | `endpoint` | 调用到 deprecated 端点的次数；用于评估何时硬下线 |
| `http_request_duration_seconds_*` | histogram | 默认 | 由 `prometheus-fastapi-instrumentator` 自动暴露 |

未安装 `prometheus-client` 时服务端走内存 fallback，可通过内部 `api_metrics.snapshot()` 读取。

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
| 410 | 端点已 Sunset 下线（v0.2 后规划） | `{"error": "endpoint sunsetted, see Link header"}` |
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

TOKEN = os.environ["MCP_ROBOT_TOKEN"]  # 独立 token，不再共用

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

### 9.5 批量关单（Issue #50）

```bash
curl -sS -X POST http://localhost:8100/admin/unresolved/bulk_resolve \
  -H "Authorization: Bearer $ADMIN_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"ids":[123,124,125],"resolved_by":"邓晖"}' | jq .
```

---

## 十、常见坑

| 坑 | 排查 |
|---|---|
| 所有接口 401 | 检查走的是 chat/admin/mcp 哪一桶，对应的 token 是否配置；未分离时回落 `LANGGRAPH_API_TOKEN` |
| 流式接收不到事件 | nginx / 代理层是否关了 buffer（`proxy_buffering off`） |
| 多店数据串了 | `inputs.site_id` 必传，记忆/unresolved 表都以 `site_id` 隔离；看 `langgraph_missing_site_id_total` 指标 |
| `paper_id` 误写成 `user_id` | 仓内已统一 `paper_id`，旧字段已全部重构（commit `389e000`） |
| MCP session 找不到 | SSE 断连后 session_id 失效，必须重新 `GET /sse` 拿新 id |
| MCP 工具不传 paper_id/site_id | 确认客户端用的是 v0.2 后的 schema；Dify 原生 MCP 客户端会按 `tools/list` 返回的 schema 填字段 |
| `/admin/unresolved` 返回 400 | `site_id` query 参数漏了 |
| 收到 `Deprecation: true` header | 按 `Link` header 指向的 successor 迁移；`Sunset` 日期之后会 410 |
| 限流 429 太敏感 | chat/admin/mcp 独立桶，调对应的 `RATE_LIMIT_*` |
| 开发环境能跑生产跑不起来 | `DEPLOY_ENV=PRODUCTION` 时强制要求 token，且关 `/docs` / `/v1/graph` |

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
