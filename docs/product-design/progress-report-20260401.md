# 8PClaw 项目进度汇报

> **日期**: 2026-04-01
> **分支**: feature/dify-langgraph-hybrid
> **本轮**: 14 commits, 65 files changed, +8402 / -1319 lines

---

## 一、本轮完成工作

### 1. 新增服务：mock-api-user（用户信息 Adapter）

- 新增 Docker 服务 `:8005`，代理 8 圈 `queryClientUser` 接口
- 根据客户机 ID（如 PC017）自动查询当前上机用户的姓名、会员 ID、等级、区域
- 连接池复用 + 偶发 400 自动重试，接口稳定性 100%

### 2. 用户画像全链路

```
用户从 PC017 打开 AI → queryClientUser → 拿到 paper_id
  → user.init → 创建/加载画像 → user_memory 注入 Agent
  → 对话中行为自动记录 → 会话结束自动学习偏好
```

- 画像字段：常玩游戏、爱吃的、偏好区域、人数、时段
- 自动学习：后台 5 分钟扫描 + 前端关窗触发（desktop-pet / webapp-conversation）
- 数据库：pclaw 库，users / user_profiles / user_sessions / user_actions / conversation_messages

### 3. 多轮上下文持久化

- 新增 `session_store.py`，用 PostgreSQL 存跨轮次状态
- `card_id`、`machine_id`、`session_id`、`user_memory`、`last_intent` 跨轮次保持
- 第 2 轮起不再重复调 queryClientUser 和 user.init
- **效果：第 2 轮查余额从 14.7s → 0.0s**

### 4. 真流式输出

- `dify_compat.py` 的 streaming 从"先执行完再切片"改为 `astream(stream_mode="updates")`
- 单 Agent 结果 dispatcher 完成后立即逐字推送
- 多 Agent 结果用 `llm.astream()` 流式融合

### 5. 架构重构（借鉴 Claude Code 设计哲学）

| 改造 | 旧 | 新 |
|------|-----|-----|
| 工具注册 | 600 行 if/elif | `tools/` 目录 + `@register_tool` 装饰器 |
| Agent 注册 | 硬编码 `_AGENT_MAP` | `@register_agent` + `AGENT_REGISTRY` |
| 错误处理 | `except: pass` | `UpstreamError` / `BusinessError` 分类 |
| 节点监控 | 无 | `@with_logging` 中间件（日志+计时） |
| 成本追踪 | 无 | `cost_tracker.py`（路径/LLM/工具/deepseek） |

### 6. 性能优化

| 场景 | 优化前 | 优化后 | 方法 |
|------|--------|--------|------|
| 查余额（第 2 轮+） | 14.7s | **0.0s** | 快速路径 + 工具缓存 + session 持久化 |
| 查消费/套餐 | 14.7s | **0.2s** | 快速路径 |
| 通宵/WiFi/价格 | 14.7s | **~5s** | 参考答案 + 单次推理 |
| 游戏推荐 | 19.0s | **~11s** | RAG 预取 + 单次推理 |
| 半日卡多少钱 | 无法回答 | **~13s** | Dify RAG 修复 + 单次推理 |

### 7. 质量控制

- 模糊问题追问：短消息 + 无关键词 → "你想问哪方面？" 而非随机分派
- 空结果检测：工具调了但没数据 → "查不到，去前台确认"
- 金额操作确认：food agent 先报价再下单

### 8. Dify RAG 修复

- 原因：docker-compose 默认 KB ID 指向 Ollama embedding 版（不可用）
- 修复：切换到 Game-RAG / FAQ-RAG（通义 text-embedding-v4）
- 验证："半日卡多少钱" → 准确返回价格

### 9. DSL 演进

```
v9.0 → v9.1: 入参精简（5个 → 2个：machine_id + site_id）
v9.1 → v9.2: Agent+MCP → HTTP Request 直调（去中间 LLM 包装）
v9.2 → v9.3: 回到 Agent + Function Calling 自定义工具
```

---

## 二、服务拓扑（当��）

```
Dify (DSL v9.3)
  └─ Agent (Function Calling)
       └─ POST /v1/agent/chat
            └─ LangGraph Server (:8100)
                 ├─ intake (身份解析 + 画像加载)
                 ├─ router (关键词 + LLM 分类)
                 ├─ dispatcher (Agent 分派)
                 │    ├─ billing_agent → mock-api-billing (:8001) → 8圈 (4544)
                 │    ├─ fault_agent   → mock-api-maintenance (:8002)
                 │    ├─ food_agent    → mock-api-menu (:8003)
                 │    ├─ game_agent    → Dify RAG (Game-RAG)
                 │    └─ faq_agent     → Dify RAG (FAQ-RAG)
                 └─ aggregator (结果融合)

mock-api-user (:8005) → 8圈 queryClientUser
mock-api-memory (:8004) → pclaw DB (画像/会话/行为)
```

---

## 三、技术指标

| 指标 | 数值 |
|------|------|
| LangGraph 工具数 | 14 个（6 域） |
| Agent 数 | 5 个 + clarify |
| 关键词覆盖 | ~140 个，命中率 ~90% |
| 快速路径覆盖 | billing/food 6 种场景 |
| 参考答案覆盖 | FAQ 20+ / Game 4 / Fault 3 |
| 工具缓存 TTL | 10 秒 |
| 会话状态 TTL | 24 小时 |
| Docker 服务数 | 6 个 |

---

## 四、待办事项

| 优先级 | 事项 | 阻塞项 |
|--------|------|--------|
| P0 | fault/food/menu 真实 API 对接 | 8 圈方提供接口 |
| P0 | desktop-pet 联调（machine_id 自动传递） | 前端开发 |
| P1 | 多门店 site_id 管理 | 业务规划 |
| P1 | 监控告警（cost_tracker → Prometheus�� | 运维 |
| P2 | Ollama 7b ���型部署（进一步提速） | 192.168.3.126 操作 |
| P2 | 会话状态过期清理定时任务 | — |

---

## 五、风险项

| 风险 | 影响 | 缓解措施 |
|------|------|---------|
| Ollama 14b 推理慢（~5s/次�� | 复杂场景 10-15s | 已有单次推理���化，可部署 7b |
| 8 圈 API 偶发 400 | 首轮身份识别失败 | adapter 层已加重试 |
| Dify RAG embedding 依赖通义云 | 网络中断则 RAG 不可用 | 可部署本地 embedding |
