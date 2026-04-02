# 8claw MVP — 编排框架选型对比

> **版本:** v1.0 | **日期:** 2026-03-24 | **作者:** 邓晖
>
> 技术验证（Dify Chatflow v4）已完成，本文档对比后续开发可选的编排方案，
> 包括继续使用 Dify（低代码）和切换到代码框架两大方向。

---

## 一、选型背景

### 1.1 项目约束

| 约束 | 说明 |
|------|------|
| 交付周期 | 4 周（W0-W3） |
| 团队技术栈 | Python + FastAPI，无 LangChain 经验 |
| 模型 | qwen2.5:7b（Ollama 本地），云端 API 做 Fallback |
| 功能需求 | 5 个 Skill（计费、报障、点单、游戏推荐、FAQ） |
| 部署环境 | 电竞馆本地服务器，Docker Compose |

### 1.2 Dify 技术验证中暴露的问题

| 问题 | 严重程度 | 详情 |
|------|---------|------|
| FunctionCalling 插件零参数工具报错 | 🔴 高 | `hjlarry/agent:0.0.1` 插件 ValidationError，无法处理无必填参数的工具 |
| Agent 幻觉（编造数据） | 🔴 高 | 点单 Agent 未调用 Tool 却返回了具体价格，只能靠 prompt 约束 |
| tool_call JSON 泄露 | 🔴 高 | Agent 将内部工具调用 JSON 直接输出给用户 |
| DSL `provider_name` UUID 不可移植 | 🟡 中 | 不同 Dify 实例 UUID 不同，DSL 无法跨环境直接使用 |
| Agent 不记忆多轮参数 | 🔴 高 | 同一会话中不会复用上一轮的 card_id / machine_id |
| 调试困难 | 🟡 中 | 出错时只能看 Dify 日志猜测原因，无法断点调试 |

---

## 二、候选方案总览

| 方案 | 类型 | 核心框架 | 学习成本 |
|------|------|---------|---------|
| A. Dify Chatflow | 低代码平台 | Dify + Ollama | 已掌握 |
| B. LangGraph + LangChain | 代码框架 | LangGraph + LangChain + Ollama | 1-2 周 |
| C. LlamaIndex + FastAPI | 代码框架 | LlamaIndex + FastAPI + Ollama | 1 周 |
| D. 纯 FastAPI + Ollama API | 代码框架 | FastAPI + Ollama 原生 API | 0（已掌握） |
| E. Dify 编排 + FastAPI 业务层 | 混合方案 | Dify（路由）+ FastAPI（业务保障） | 低 |

---

## 三、方案详细对比

### 3.1 方案 A: Dify Chatflow（当前方案）

**架构：**

```
LobeChat → dify2openai → Dify Chatflow
                           ├── 意图分类器
                           ├── 计费 Agent → billing API
                           ├── 运维 Agent → maintenance API
                           ├── 点单 Agent → menu API
                           ├── 游戏 LLM → 知识库
                           └── FAQ Agent → 知识库 + billing API
```

**优势：**

- 可视化编排，拖拽配置，非开发人员也能调整 Prompt
- 内置知识库 RAG，上传文件即可用，不需要自建向量库
- 内置对话日志、调用链追踪
- Docker Compose 一键部署，包含全部依赖（PostgreSQL、Redis、Weaviate）
- 陈洪印（业务角色）可以独立配置 Agent 和调优 Prompt

**劣势：**

- 平台级 bug 无法自行修复（插件 ValidationError、tool_call 泄露）
- 防幻觉只能靠 prompt，无法代码级校验
- 多轮参数记忆需要复杂的 Conversation Variable 配置
- DSL 不可移植，每次部署需手动配置 Custom Tool
- 调试困难，出错时是黑盒
- 依赖 Dify 版本更新修复问题，排期不可控

**适合场景：** 快速原型验证、非开发团队主导的项目

---

### 3.2 方案 B: LangGraph + LangChain

**架构：**

```
LobeChat → FastAPI Gateway
             ├── LangGraph StateGraph
             │    ├── Supervisor Node（意图分类）
             │    ├── Billing Agent Node → billing API
             │    ├── Fault Agent Node → maintenance API
             │    ├── Food Agent Node → menu API
             │    ├── Game RAG Node → 向量库
             │    └── FAQ RAG Node → 向量库
             ├── LangChain ChatOllama（模型调用）
             ├── LangChain VectorStore（RAG）
             └── LangSmith（可观测性）
```

**优势：**

- LangGraph 的 StateGraph 天然适合 Supervisor → 子 Agent 路由模式
- 意图分类、Tool Calling、RAG、多轮对话全部原生支持
- Ollama 一等公民支持（`ChatOllama`）
- LangSmith 提供调用链追踪，每一步 LLM 输入输出都可审计
- 最大的 LLM 框架生态，社区活跃，中文教程丰富
- 状态管理内置，多轮参数记忆可通过 StateGraph 的 state 实现

**劣势：**

- **过度抽象**：chains on top of chains，调试时堆栈 10 层深
- **API 不稳定**：0.x 版本频繁 breaking change，升级有迁移成本
- **依赖膨胀**：完整安装拉入大量可选 provider，Docker 镜像显著变大
- **学习曲线陡**：LangChain 基础 2-3 天，LangGraph 生产级使用需 1-2 周
- "Magic" 太多，出 bug 时难以定位是框架问题还是业务问题

**适合场景：** 长期维护的产品、团队有 LangChain 经验、需要复杂 Agent 协作

**代码示例：**

```python
from langgraph.graph import StateGraph, END
from langchain_ollama import ChatOllama

llm = ChatOllama(model="qwen2.5:7b")

# 定义状态
class AgentState(TypedDict):
    messages: list
    intent: str
    card_id: str
    machine_id: str

# Supervisor 节点 — 意图分类
def classify_intent(state: AgentState):
    response = llm.invoke([
        SystemMessage(content=CLASSIFIER_PROMPT),
        HumanMessage(content=state["messages"][-1].content)
    ])
    return {"intent": parse_intent(response.content)}

# 路由
def route(state: AgentState):
    return state["intent"]  # → "billing" / "fault" / "food" / "game" / "faq"

# 构建图
graph = StateGraph(AgentState)
graph.add_node("classifier", classify_intent)
graph.add_node("billing", billing_agent)
graph.add_node("fault", fault_agent)
graph.add_node("food", food_agent)
graph.add_node("game", game_rag)
graph.add_node("faq", faq_rag)

graph.set_entry_point("classifier")
graph.add_conditional_edges("classifier", route, {
    "billing": "billing",
    "fault": "fault",
    "food": "food",
    "game": "game",
    "faq": "faq",
})
for node in ["billing", "fault", "food", "game", "faq"]:
    graph.add_edge(node, END)

app = graph.compile()
```

---

### 3.3 方案 C: LlamaIndex + FastAPI

**架构：**

```
LobeChat → FastAPI Gateway
             ├── Intent Classifier（LLM 调用）
             ├── LlamaIndex QueryEngine（RAG）
             │    ├── 游戏知识库 Index
             │    └── FAQ 知识库 Index
             ├── LlamaIndex FunctionCallingAgent
             │    ├── Billing Tools
             │    ├── Fault Tools
             │    └── Menu Tools
             └── Ollama LLM Backend
```

**优势：**

- **RAG 能力业界最强**：文档分块、Embedding、检索策略比 LangChain 更精细
- QueryEngine 可直接暴露为 Agent Tool，Agentic RAG 实现干净
- 抽象比 LangChain 少，代码更直观
- 适合知识库检索（游戏推荐、FAQ）占比大的场景

**劣势：**

- Agent 编排能力弱于 LangGraph，意图路由需要自己实现
- 多 Agent 协作模式（`AgentWorkflow`）较新，不够成熟
- 社区规模和中文资源少于 LangChain
- 多轮对话状态管理需要额外实现

**适合场景：** RAG 是核心功能、Tool Calling 相对简单的项目

**代码示例：**

```python
from llama_index.core import VectorStoreIndex, SimpleDirectoryReader
from llama_index.llms.ollama import Ollama
from llama_index.core.agent import FunctionCallingAgent
from llama_index.core.tools import FunctionTool, QueryEngineTool

llm = Ollama(model="qwen2.5:7b")

# RAG — 游戏知识库
game_docs = SimpleDirectoryReader("knowledge-base/game").load_data()
game_index = VectorStoreIndex.from_documents(game_docs)
game_tool = QueryEngineTool.from_defaults(
    query_engine=game_index.as_query_engine(llm=llm),
    name="game_recommend",
    description="搜索游戏信息和推荐"
)

# Tool Calling — 计费工具
def balance_query(card_id: str) -> dict:
    """查询会员余额"""
    return httpx.get(f"http://localhost:8001/api/balance/{card_id}").json()

billing_tool = FunctionTool.from_defaults(fn=balance_query)

# Agent
agent = FunctionCallingAgent.from_tools(
    tools=[billing_tool, game_tool],
    llm=llm,
)
response = agent.chat("卡号CARD001，查余额")
```

---

### 3.4 方案 D: 纯 FastAPI + Ollama API

**架构：**

```
LobeChat → FastAPI（OpenAI 兼容接口）
             ├── IntentClassifier（Ollama /v1/chat/completions）
             ├── SkillRegistry
             │    ├── BillingSkill → billing API
             │    ├── FaultSkill → maintenance API
             │    ├── MenuSkill → menu API
             │    ├── GameSkill → chromadb 向量检索
             │    └── FAQSkill → chromadb 向量检索
             ├── ConversationStore（Redis/PostgreSQL）
             └── Ollama（qwen2.5:7b）
```

**优势：**

- **零学习成本**，团队直接上手
- **完全可控**：防幻觉逻辑、会话状态、参数记忆全部代码实现
- 没有框架级 bug，不会被 Dify 插件或 LangChain 版本影响
- Docker 镜像小（FastAPI + uvicorn + httpx + chromadb），部署轻量
- Ollama 原生支持 `tools` 参数（OpenAI 兼容格式），FunctionCalling 不需要额外框架
- 可断点调试每一行代码

**劣势：**

- RAG 的 chunking、embedding、检索需要自己实现（但可用 chromadb 简化）
- 没有可视化编排界面，Prompt 调试靠日志和测试脚本
- 没有内置 observability，需要自己加 logging / OpenTelemetry
- 规模变大后需要自己设计 Tool 注册/发现机制
- 非开发人员（陈洪印）无法独立调整 Agent 配置

**适合场景：** 团队技术能力强、对可控性要求高、交付时间紧

**代码示例：**

```python
import httpx
from fastapi import FastAPI

app = FastAPI(title="8claw Agent")

OLLAMA_URL = "http://localhost:11434/v1/chat/completions"

# ============ 意图分类 ============
CLASSIFIER_PROMPT = """你是意图分类器。根据用户输入返回 JSON：
{"intent": "billing|fault|food|game|faq"}
规则：
1. 带卡号的账户查询 → billing
2. 电脑故障、蓝屏、死机 → fault
3. 吃的喝的、菜单、下单 → food
4. 游戏推荐、好玩的 → game
5. 其他（WiFi、价格、营业时间）→ faq"""

async def classify(query: str) -> str:
    async with httpx.AsyncClient() as client:
        resp = await client.post(OLLAMA_URL, json={
            "model": "qwen2.5:7b",
            "messages": [
                {"role": "system", "content": CLASSIFIER_PROMPT},
                {"role": "user", "content": query}
            ],
            "response_format": {"type": "json_object"},
        })
        return resp.json()["choices"][0]["message"]["content"]

# ============ Skill 注册 ============
SKILLS = {}

def register_skill(name):
    def decorator(cls):
        SKILLS[name] = cls()
        return cls
    return decorator

# ============ 计费 Skill ============
BILLING_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "balance_query",
            "description": "查询会员余额，需要 card_id",
            "parameters": {
                "type": "object",
                "required": ["card_id"],
                "properties": {
                    "card_id": {"type": "string", "description": "会员卡号"}
                }
            }
        }
    },
    # ... consume_records, package_query
]

@register_skill("billing")
class BillingSkill:
    async def handle(self, query: str, messages: list) -> str:
        async with httpx.AsyncClient() as client:
            # 1. 让 LLM 决定调哪个工具
            resp = await client.post(OLLAMA_URL, json={
                "model": "qwen2.5:7b",
                "messages": messages,
                "tools": BILLING_TOOLS,
            })
            msg = resp.json()["choices"][0]["message"]

            # 2. 如果有 tool_call，执行工具
            if msg.get("tool_calls"):
                tool_call = msg["tool_calls"][0]
                fn_name = tool_call["function"]["name"]
                args = json.loads(tool_call["function"]["arguments"])
                tool_result = await self.call_api(fn_name, args)

                # 3. 校验结果（防幻觉）
                if "error" in tool_result:
                    return "系统暂时繁忙，请稍后再试或联系前台"

                # 4. 把工具结果喂回 LLM 生成最终回复
                messages.append(msg)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call["id"],
                    "content": json.dumps(tool_result, ensure_ascii=False)
                })
                final = await client.post(OLLAMA_URL, json={
                    "model": "qwen2.5:7b",
                    "messages": messages,
                })
                return final.json()["choices"][0]["message"]["content"]

            return msg["content"]

    async def call_api(self, fn_name: str, args: dict) -> dict:
        url_map = {
            "balance_query": "http://localhost:8001/api/balance/{card_id}",
            "consume_records": "http://localhost:8001/api/consume/{card_id}",
            "package_query": "http://localhost:8001/api/package/{card_id}",
        }
        url = url_map[fn_name].format(**args)
        async with httpx.AsyncClient() as client:
            resp = await client.get(url)
            return resp.json()

# ============ RAG Skill（游戏/FAQ） ============
import chromadb

chroma = chromadb.PersistentClient(path="./chroma_db")
game_collection = chroma.get_or_create_collection("game_kb")
faq_collection = chroma.get_or_create_collection("faq_kb")

@register_skill("game")
class GameSkill:
    async def handle(self, query: str, messages: list) -> str:
        # 向量检索
        results = game_collection.query(query_texts=[query], n_results=3)
        context = "\n".join(results["documents"][0])

        async with httpx.AsyncClient() as client:
            resp = await client.post(OLLAMA_URL, json={
                "model": "qwen2.5:7b",
                "messages": [
                    {"role": "system", "content": f"根据以下信息推荐游戏：\n{context}"},
                    {"role": "user", "content": query},
                ],
            })
            return resp.json()["choices"][0]["message"]["content"]

# ============ 主入口 ============
@app.post("/v1/chat/completions")
async def chat(request: ChatRequest):
    intent_json = await classify(request.messages[-1]["content"])
    intent = json.loads(intent_json)["intent"]
    skill = SKILLS[intent]
    answer = await skill.handle(request.messages[-1]["content"], request.messages)
    return {"choices": [{"message": {"role": "assistant", "content": answer}}]}
```

---

### 3.5 方案 E: Dify 编排 + FastAPI 业务层（混合方案）

**架构：**

```
LobeChat → dify2openai → Dify Chatflow
                           ├── 意图分类器（Dify 做）
                           ├── 知识库检索（Dify 做）
                           ├── Agent 节点 → FastAPI Smart Adapter
                           │                 ├── 参数记忆/会话状态
                           │                 ├── 数据校验/防幻觉
                           │                 ├── 字段映射
                           │                 └── 真实 API 对接
                           └── 回复（Dify 做）
```

**优势：**

- 保留 Dify 可视化优势（路由、知识库、Prompt 调试）
- FastAPI 层解决 Dify 解决不了的问题（参数记忆、防幻觉、数据校验）
- 渐进式迁移 — 不需要一次性替换 Dify
- 陈洪印仍可在 Dify 控制台调 Prompt

**劣势：**

- 两套系统维护成本高
- 仍然受 Dify 平台 bug 影响（插件 ValidationError 等）
- 架构复杂度增加，出问题需要同时排查 Dify 和 FastAPI

**适合场景：** 想保留 Dify 优势但需要补充代码级控制的过渡方案

---

## 四、全维度对比矩阵

| 维度 | A. Dify | B. LangGraph | C. LlamaIndex | D. 纯 FastAPI | E. 混合 |
|------|---------|-------------|---------------|-------------|---------|
| **意图分类** | ✅ 内置 | ✅ StateGraph | ⚠️ 需自己写 | ⚠️ 需自己写 | ✅ Dify |
| **Tool Calling** | ⚠️ 插件有 bug | ✅ 原生 | ✅ 原生 | ✅ Ollama 原生 | ⚠️ 仍受插件限制 |
| **RAG 知识库** | ✅ 上传即用 | ✅ 多种后端 | ✅✅ 最强 | ⚠️ 需自建 | ✅ Dify |
| **多轮对话** | ⚠️ 不记忆参数 | ✅ State 管理 | ⚠️ 需自己加 | ✅ 代码实现 | ⚠️ 需 FastAPI 补充 |
| **防幻觉** | ❌ 只能 prompt | ✅ 可代码校验 | ✅ 可代码校验 | ✅ 可代码校验 | ✅ FastAPI 层 |
| **可调试性** | ❌ 黑盒 | ⚠️ 堆栈深 | ✅ 较透明 | ✅✅ 完全透明 | ⚠️ 两层排查 |
| **学习成本** | 零 | 高（1-2 周） | 中（1 周） | 零 | 低 |
| **部署复杂度** | 高（12+ 容器） | 低（1-2 容器） | 低（1-2 容器） | 最低（1 容器） | 高（12+ 容器） |
| **非开发者可调** | ✅ | ❌ | ❌ | ❌ | ✅ Dify 部分 |
| **跨环境移植** | ❌ UUID 问题 | ✅ 代码即配置 | ✅ 代码即配置 | ✅ 代码即配置 | ❌ 仍有 UUID |
| **长期维护** | 受 Dify 版本影响 | 受 LangChain 版本影响 | 较稳定 | 完全自主 | 两方都影响 |

---

## 五、不推荐的框架

| 框架 | 原因 |
|------|------|
| Semantic Kernel (Python) | Python SDK 是二等公民，文档和社区偏 C#/.NET |
| CrewAI | 定位是任务协作（研究、写作），不适合客服对话场景 |
| AutoGen | 定位是 Agent 间协作，不适合单用户交互式聊天 |

---

## 六、决策建议

### 6.1 按团队能力推荐

| 团队情况 | 推荐方案 |
|----------|---------|
| 有 LangChain 经验 + 时间充裕 | B. LangGraph |
| RAG 质量是第一优先 | C. LlamaIndex |
| FastAPI 熟练 + 快速交付 | **D. 纯 FastAPI** |
| 需要非开发者参与 Prompt 调优 | E. 混合方案 |
| 仅做 Demo 或原型 | A. Dify |

### 6.2 按项目阶段推荐

| 阶段 | 推荐 | 原因 |
|------|------|------|
| MVP（当前，4 周） | D. 纯 FastAPI 或 E. 混合 | 零学习成本，快速交付 |
| V2（功能扩展） | B. LangGraph 或 C. LlamaIndex | 需要更强的编排和 RAG |
| V3（规模化部署） | B. LangGraph + LangSmith | 需要可观测性和复杂工作流 |

### 6.3 本项目推荐

**首选：方案 D（纯 FastAPI + Ollama API）**

理由：
1. 团队已掌握 FastAPI，零学习成本
2. Ollama 原生支持 OpenAI 兼容的 `tools` 参数，FunctionCalling 无需额外框架
3. 防幻觉、参数记忆、会话状态等 Dify 痛点全部可用代码解决
4. 部署最轻量 — 1 个 FastAPI 容器 + Ollama + chromadb
5. 代码即配置，Git 管理，无 UUID 移植问题
6. 后续可无缝引入 LangGraph — FastAPI 的 Skill 代码可直接作为 LangGraph 的 Node 复用

**备选：方案 E（Dify + FastAPI 混合）**

如果陈洪印需要在 Dify 界面调 Prompt，可以保留 Dify 做路由和知识库，FastAPI 做业务保障层。但要接受仍然受 Dify 插件 bug 影响的风险。

---

## 七、方案 D 技术栈清单

如果采用方案 D，完整技术栈如下：

| 层 | 组件 | 说明 |
|----|------|------|
| 前端 | LobeChat | 聊天界面 |
| API 网关 | FastAPI | OpenAI 兼容 `/v1/chat/completions` |
| 意图分类 | Ollama + Prompt | JSON 格式输出意图 |
| Skill 层 | Python classes | 每个 Skill 独立模块 |
| Tool Calling | Ollama `tools` 参数 | 原生 OpenAI 格式 |
| RAG | chromadb | 嵌入式向量库，pip install 即用 |
| Embedding | Ollama `nomic-embed-text` | 本地 Embedding 模型 |
| 会话存储 | Redis 或 PostgreSQL | 多轮对话历史 + 参数缓存 |
| 业务 API | 3 个 FastAPI 服务 | billing / maintenance / menu |
| 模型 | Ollama + qwen2.5:7b | 本地推理 |
| 部署 | Docker Compose | 所有服务统一编排 |
