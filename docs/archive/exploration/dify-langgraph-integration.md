# Dify 中使用 LangGraph — 集成方案探索

> **日期:** 2026-03-30 | **目标:** 在 Dify 工作流内调用 LangGraph 的多 Agent 编排能力

---

## 问题

当前 v8 架构是 **LangGraph 替代 Dify**（webapp → LangGraph → Mock APIs），Dify 降级为 RAG 后端。
但我们希望探索 **在 Dify 工作流内部使用 LangGraph**，保留 Dify 的可视化编排优势。

---

## Dify 的 5 种扩展机制

| 方式 | 原理 | 流式支持 | 复杂度 | 适用场景 |
|------|------|---------|--------|---------|
| ① API 工具 | OpenAPI spec 注册为工具 | ❌ 阻塞 | 低 | 简单查询 |
| ② HTTP 请求节点 | Chatflow 中直接发 HTTP | ❌ 阻塞 | 低 | 简单调用 |
| ③ MCP 工具 | Model Context Protocol (SSE) | ✅ 流式 | 中 | **推荐** |
| ④ Dify 插件 | Plugin Daemon 托管 | ✅ 流式 | 高 | 深度集成 |
| ⑤ Code 节点 | Sandbox 执行 Python | ❌ 阻塞 | 低 | 轻量逻辑 |

---

## 推荐方案: ③ MCP 工具集成

### 为什么选 MCP

1. **Dify 原生支持 MCP** — `core/tools/mcp_tool/` 已有完整的 SSE 流式调用链路
2. **流式响应** — MCP 基于 SSE，LangGraph 的多步执行过程可以实时推送给 Dify
3. **无需改 Dify 源码** — 在 Dify 后台注册一个 MCP Server 即可
4. **工具粒度灵活** — 可以暴露整个 graph 为一个工具，也可以拆分为多个工具

### 架构

```
┌─────────────────────────────────────────────────────────────┐
│ Dify Chatflow (可视化编排)                                    │
│                                                             │
│  [用户输入] → [意图分类节点] → [条件路由]                       │
│                                    │                        │
│                    ┌───────────────┼───────────────┐        │
│                    ↓               ↓               ↓        │
│              [计费 Agent]    [游戏推荐]      [多意图处理]     │
│              (Dify原生Agent) (KB检索+LLM)   (MCP工具调用)   │
│                                                ↓            │
│                                    ┌───────────────────┐    │
│                                    │ MCP: LangGraph    │    │
│                                    │ multi_agent_run   │    │
│                                    └─────────┬─────────┘    │
│                                              ↓              │
│                                        [Answer节点]          │
└──────────────────────────────────────────┬──────────────────┘
                                           │ SSE
                                    ┌──────▼──────┐
                                    │ LangGraph   │
                                    │ MCP Server  │
                                    │ :8100       │
                                    │             │
                                    │ dispatcher  │
                                    │ ├ billing   │
                                    │ ├ fault     │
                                    │ ├ food      │
                                    │ ├ game      │
                                    │ └ faq       │
                                    └─────────────┘
```

### 核心思路

**简单意图 → Dify 原生处理**（保留 v7 的 Agent 节点，利用 Dify 的可视化优势）
**复杂/多意图 → 通过 MCP 调用 LangGraph**（利用 LangGraph 的多 Agent 编排能力）

这样 Dify 仍然是主控，LangGraph 作为 Dify 的一个"超级工具"被调用。

---

## 实现方案

### Step 1: LangGraph 侧 — 实现 MCP Server

在 `langgraph-server/` 中增加 MCP 协议支持。Dify 的 MCP 客户端通过 HTTP+SSE 调用。

```python
# langgraph-server/mcp_server.py

@app.post("/mcp/tools/list")
async def mcp_list_tools():
    """MCP: 列出可用工具"""
    return {
        "tools": [
            {
                "name": "multi_agent_run",
                "description": "多 Agent 协同处理复杂/多意图请求。"
                    "输入用户消息和上下文，自动拆分意图、分派 Agent、融合结果。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "用户消息"},
                        "card_id": {"type": "string", "description": "会员卡号"},
                        "machine_id": {"type": "string", "description": "机器号"},
                        "user_id": {"type": "string", "description": "用户ID"},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "smart_route",
                "description": "智能意图路由。分析用户消息，返回意图分类和置信度。",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                    },
                    "required": ["query"],
                },
            },
        ]
    }


@app.post("/mcp/tools/call")
async def mcp_call_tool(request):
    """MCP: 执行工具调用，返回 SSE 流"""
    tool_name = request.name
    args = request.arguments

    if tool_name == "multi_agent_run":
        # 执行完整的多 Agent 编排图
        result = await compiled_graph.ainvoke({
            "messages": [HumanMessage(content=args["query"])],
            "card_id": args.get("card_id", ""),
            "machine_id": args.get("machine_id", ""),
        })
        return {"content": [{"type": "text", "text": result["response"]}]}

    elif tool_name == "smart_route":
        # 只执行路由，返回意图分类
        ...
```

### Step 2: Dify 侧 — 注册 MCP Server

在 Dify 后台:
1. 进入 **工具** → **MCP**
2. 添加 MCP Server: `http://langgraph-server:8100/mcp`
3. Dify 自动发现 `multi_agent_run` 和 `smart_route` 工具

### Step 3: Dify Chatflow — 混合编排

```yaml
# v9 Chatflow 设计
用户输入
  → 关键词预判 (Code节点, 复用 v7 逻辑)
  → 意图分类 (LLM Classifier)
    ├─ billing (单意图) → Dify 原生 Agent (复用 v7)
    ├─ fault (单意图)   → Dify 原生 Agent (复用 v7)
    ├─ food (单意图)    → Dify 原生 Agent (复用 v7)
    ├─ game (单意图)    → KB检索 + LLM (复用 v7)
    ├─ faq (单意图)     → KB检索 + Agent (复用 v7)
    └─ multi/complex    → MCP: multi_agent_run ← LangGraph 处理
  → Answer
```

**关键点：只有复杂/多意图场景才走 LangGraph，简单场景继续用 Dify 原生能力。**

---

## 三种集成深度对比

### Level 1: LangGraph 作为单个工具（最简）

```
Dify Chatflow → MCP Tool (multi_agent_run) → LangGraph → 返回文本
```

- Dify 把 LangGraph 当作一个黑盒工具
- 只在 multi/complex 意图时调用
- 返回纯文本，Dify 直接输出

### Level 2: LangGraph 提供多个专项工具（推荐）

```
Dify Chatflow → MCP Tool (smart_route)      → 获取路由结果
             → MCP Tool (billing_query)     → 计费查询
             → MCP Tool (fault_handle)      → 故障处理
             → MCP Tool (multi_agent_run)   → 多意图编排
```

- LangGraph 暴露多个 MCP 工具
- Dify Agent 节点可以选择性调用
- 保留 Dify 的可视化控制 + LangGraph 的 Agent 推理能力

### Level 3: LangGraph 替代 Dify 的 Agent 策略（最深）

```
Dify Chatflow → Agent节点 (策略=LangGraph) → LangGraph ReAct 循环
```

- 开发 Dify 插件，注册新的 Agent 策略（如 "LangGraph ReAct"）
- Dify Agent 节点的推理循环由 LangGraph 驱动
- 需要修改 Dify 插件代码，复杂度高

---

## 推荐路径: Level 2

### 理由

1. **保留 Dify 可视化** — 业务团队可以在 Dify 后台看到完整流程、调整路由
2. **保留 v7 的成果** — 单意图场景继续用 Dify 原生 Agent，已经验证稳定
3. **LangGraph 只处理增量** — 多意图/复杂场景才调 LangGraph，风险可控
4. **渐进式迁移** — 随着信心增加，可以逐步把更多 Agent 迁到 LangGraph

### 暴露的 MCP 工具

| 工具名 | 用途 | 何时调用 |
|--------|------|---------|
| `smart_route` | 智能意图分类 + 置信度 | 替代 Dify 的 question-classifier，更准确 |
| `multi_agent_run` | 多 Agent 协同编排 | router 判断为 multi 时调用 |
| `billing_agent_run` | 计费 Agent (ReAct) | 可选：替代 Dify 原生 billing Agent |
| `fault_agent_run` | 故障 Agent (ReAct) | 可选：替代 Dify 原生 fault Agent |
| `memory_recall` | 用户记忆检索 | 对话开始时拉取用户画像 |

---

## v7 / v8 / v9 演进路线

```
v7 (当前生产)           v8 (已验证)              v9 (目标)
─────────────          ──────────────          ──────────────
Dify 做一切             LangGraph 做一切         Dify + LangGraph 混合
  ↓ 问题:               ↓ 问题:                  ↓ 解决:
  单意图限制             失去 Dify 可视化          Dify 管简单意图
  无多 Agent             KB 需要额外对接           LangGraph 管复杂意图
                        业务团队无法可视化编辑      两者优势互补
```

| 维度 | v7 | v8 | v9 (目标) |
|------|----|----|-----------|
| 编排入口 | Dify | LangGraph | **Dify** |
| 简单意图 | Dify Agent | LangGraph Agent | **Dify Agent** (复用 v7) |
| 多意图 | ❌ | LangGraph dispatcher | **Dify → MCP → LangGraph** |
| KB/RAG | Dify 内置 | Dify API (外部) | **Dify 内置** (最佳) |
| 可视化编辑 | ✅ | ❌ | ✅ |
| 业务团队维护 | ✅ | ❌ | ✅ |

---

## 下一步实施

1. **在 langgraph-server 中实现 MCP 协议端点** (`/mcp/tools/list`, `/mcp/tools/call`)
2. **在 Dify 后台注册 LangGraph MCP Server**
3. **创建 v9 Chatflow DSL** — 基于 v7，增加 multi 分支调 MCP 工具
4. **测试** — v7 原有用例不退化 + 新增多意图用例通过
