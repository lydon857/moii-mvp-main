# 8claw MVP — Agent 开发前置探索

> **版本:** v1.0 | **日期:** 2026-03-24 | **状态:** 探索中
>
> 技术验证（v4 Chatflow 16/16 通过）已完成，本文档梳理 Agent 开发侧的
> 已验证结论、待探索课题、以及进入正式开发前必须回答的问题。

---

## 一、已验证结论（不需要再探索）

```mermaid
flowchart TB
    subgraph verified["✅ 已验证"]
        V1["Chatflow v4 架构\n14节点13边\n5路意图分类"]
        V2["Agent 策略\nFunctionCalling\n(hjlarry/agent:0.0.1)"]
        V3["Mock API\n8个 operationId\nFastAPI + OpenAPI"]
        V4["知识库检索\n游戏 KB + FAQ KB\nDify Knowledge Retrieval"]
        V5["意图分类器\n5类路由准确\n含边界case"]
        V6["自动化测试\n16条用例 100%通过\nDify Chat API blocking"]
    end

    style verified fill:#69db7c,color:#000
```

**关键结论速查：**

| 决策 | 结论 | 原因 |
|------|------|------|
| Agent 策略 | FunctionCalling，弃用 ReAct | qwen2.5:7b 无法维持 ReAct 思维链 |
| 游戏推荐节点 | LLM 节点，非 Agent 节点 | 不需要工具调用，用 `{{#context#}}` 注入知识库 |
| MCP 配置 | `mcp_servers_config = "{}"` | 空字符串会导致插件回退默认配置 |
| 意图分类 | 不带卡号的价格咨询 → FAQ | 需在 instruction 中明确规则 |
| FAQ Agent | 禁止询问卡号 | 7b 模型需强语气 prompt 约束 |

---

## 二、待探索课题总览

```mermaid
flowchart TB
    subgraph explore["待探索"]
        E1["1. 真实 API 对接模式"]
        E2["2. 多轮对话上下文管理"]
        E3["3. 新增 Tool 的标准流程"]
        E4["4. 多门店配置方案"]
        E5["5. 模型升级路径"]
        E6["6. Agent 错误处理与兜底"]
        E7["7. 参数提取增强"]
    end

    E1 -->|"最高优先"| P0["P0"]
    E2 -->|"高"| P0
    E3 -->|"高"| P0
    E4 -->|"中"| P1["P1"]
    E5 -->|"中"| P1
    E6 -->|"中"| P1
    E7 -->|"低"| P2["P2"]

    style P0 fill:#ff6b6b,color:#fff
    style P1 fill:#ffa94d,color:#000
    style P2 fill:#4dabf7,color:#fff
```

---

## 三、P0 探索课题

### 3.1 真实 API 对接模式

**问题：** Mock API 已验证通过，但真实 8 圈/无盘系统 API 的字段、鉴权、错误码都可能不同。需要确定一种平滑的替换策略。

**当前 Mock 架构：**

```mermaid
flowchart LR
    A["Dify Agent"] -->|"HTTP GET/POST"| B["Mock API\n:8000"]
    B -->|"硬编码返回"| A

    style B fill:#ffa94d,color:#000
```

**探索方向 — 三种对接模式：**

```mermaid
flowchart TB
    subgraph 方案A["方案A: 直接替换"]
        A1["Dify Agent"] -->|"改 OpenAPI\nservers.url"| A2["真实 API"]
    end

    subgraph 方案B["方案B: Adapter 代理"]
        B1["Dify Agent"] --> B2["8claw API\nAdapter\n(FastAPI)"]
        B2 -->|"转换请求格式"| B3["真实 API"]
        B3 -->|"转换响应格式"| B2
    end

    subgraph 方案C["方案C: Dify 内置 HTTP 节点"]
        C1["Chatflow\nHTTP Request 节点"] -->|"直连"| C2["真实 API"]
        C1 -->|"Code 节点\n转换结果"| C3["Agent 节点"]
    end

    style 方案A fill:#69db7c,color:#000
    style 方案B fill:#4dabf7,color:#fff
    style 方案C fill:#9775fa,color:#fff
```

**各方案对比：**

| 方案 | 适用场景 | 优点 | 缺点 |
|------|----------|------|------|
| A. 直接替换 | 真实 API 字段与 Mock 完全一致 | 零代码改动 | 现实中几乎不可能 |
| B. Adapter 代理 | 字段名/格式/鉴权不同（最可能） | Mock API 代码可复用为 Adapter | 多一层网络跳转 |
| C. Dify HTTP 节点 | 简单接口、无需复杂转换 | 全在 Dify 内配置 | 复杂逻辑难维护 |

**建议：** 采用 **方案 B — Adapter 代理**，将现有 `mock-api/main.py` 演进为 Adapter 层。

**需要验证的问题：**

- [ ] Adapter 模式下，Dify Custom Tool 的 OpenAPI Schema 是否需要变更？
- [ ] 8 圈 API 的鉴权方式（Token / API Key / Session）如何在 Adapter 层透传？
- [ ] 真实 API 的错误码如何映射为 Agent 可理解的错误消息？

**Mock → Adapter 演进示例：**

```python
# === 当前 Mock 模式 ===
@app.get("/api/balance/{card_id}")
def get_balance(card_id: str):
    return {"balance": 50.5, "username": "测试用户", "card_id": card_id}

# === 演进为 Adapter 模式 ===
import httpx

REAL_API_BASE = "https://api.8quan.com/v1"
REAL_API_TOKEN = os.getenv("BAQUAN_API_TOKEN")

@app.get("/api/balance/{card_id}")
async def get_balance(card_id: str):
    async with httpx.AsyncClient() as client:
        # 1. 调用真实 API（字段名可能不同）
        resp = await client.get(
            f"{REAL_API_BASE}/member/balance",
            params={"memberCardNo": card_id},  # 真实字段名
            headers={"Authorization": f"Bearer {REAL_API_TOKEN}"}
        )
        data = resp.json()

        # 2. 转换为 Dify Agent 期望的格式
        return {
            "balance": data["accountBalance"],   # 字段映射
            "username": data["memberName"],       # 字段映射
            "card_id": card_id
        }
```

---

### 3.2 多轮对话上下文管理

**问题：** 当前测试都是单轮对话。实际场景中用户会连续追问：

```
用户: 卡号 CARD001，查余额
助手: 您的余额为 50.5 元
用户: 那消费记录呢？          ← 这里需要记住 card_id = CARD001
用户: PC003 蓝屏了
助手: 已报障，工单号 T-PC003-001
用户: 现在好了，帮我重启一下  ← 需要记住 machine_id = PC003
```

**探索方向：**

```mermaid
flowchart TB
    Q1{"Dify Chatflow 是否\n自动传递上下文?"} -->|"是"| A1["验证: 连续对话中\ncard_id 是否自动保留"]
    Q1 -->|"否"| A2["方案: 用 Conversation Variable\n存储 card_id / machine_id"]

    A1 --> T1["测试用例:\n1. 查余额(带卡号)\n2. 查消费(不带卡号)\n→ 看是否自动用上次的卡号"]

    A2 --> T2["探索:\n1. Chatflow 变量节点如何配置\n2. 变量在跨 Agent 间如何传递"]

    style Q1 fill:#ffa94d,color:#000
```

**需要验证的问题：**

- [ ] Dify Chatflow 的 `conversation_id` 是否自动保持上下文？
- [ ] 跨不同 Agent 路由时（计费→运维），上下文是否丢失？
- [ ] 是否需要用 `conversation_variables` 显式存储关键参数？
- [ ] 连续 10 轮对话后，响应延迟是否增加？

**验证方法：**

```python
# 在 test-v4.py 基础上新增多轮对话测试
MULTI_TURN_TESTS = [
    # 同一 conversation_id 连续发送
    {
        "name": "计费多轮-上下文保持",
        "turns": [
            {"query": "卡号CARD001，查余额", "expect": ["余额", "50.5"]},
            {"query": "消费记录呢？", "expect": ["消费", "记录"]},  # 不再提供卡号
            {"query": "有什么套餐？", "expect": ["套餐", "元"]},     # 仍不提供卡号
        ]
    },
    {
        "name": "跨意图-上下文切换",
        "turns": [
            {"query": "卡号CARD001，查余额", "expect": ["余额"]},
            {"query": "PC003蓝屏了", "expect": ["报障", "工单"]},    # 切换到运维
            {"query": "卡里还剩多少钱？", "expect": ["余额"]},       # 回到计费，记得卡号吗？
        ]
    },
]
```

---

### 3.3 新增 Tool 的标准流程

**问题：** 当前有 8 个 Tool，后续需要扩展更多。需要建立一套标准化的 Tool 开发→接入→测试流程。

**当前 Tool 接入 Dify 的方式：**

```mermaid
flowchart LR
    A["编写 FastAPI 接口\nmain.py"] --> B["编写 OpenAPI Schema\ndify-tools-openapi.json"]
    B --> C["Dify 控制台\n导入 Custom Tool"]
    C --> D["在 Agent 节点\n选择 Tool"]
    D --> E["编写 Agent Prompt\n描述何时调用"]
    E --> F["添加测试用例\ntest-v4.py"]

    style C fill:#ffa94d,color:#000
```

**痛点：** 步骤 C 和 D 必须在 Dify 网页控制台手动操作，无法通过代码/DSL 自动化。

**需要探索的问题：**

- [ ] Dify 是否支持通过 API 导入 Custom Tool？（减少手动操作）
- [ ] DSL 文件中 `provider_name` 的 UUID 是否固定？换环境部署时是否需要重新配置？
- [ ] 一个 Custom Tool Provider 可以挂载多少个 operationId？是否有上限？
- [ ] 是否可以把所有 Tool 都放在同一个 OpenAPI Schema 文件中？

**当前 DSL 中的 Tool 绑定方式（需要关注）：**

```yaml
# 来自 8claw-chatflowv4.yml
provider_name: 9a73eb8a-89f6-43a4-a9f3-5cfdd709c7ac  # ← 这是 UUID！
tool_name: balance_query
type: api
```

> ⚠️ `provider_name` 是 Dify 自动生成的 UUID，不同环境（开发/生产/不同电竞馆）会不同。
> 这意味着 **DSL 文件不能直接跨环境使用**，需要探索自动化配置方案。

**需要探索的问题（补充）：**

- [ ] DSL 导入到新环境后，Custom Tool 的 `provider_name` 如何自动映射？
- [ ] 是否需要一个部署脚本来自动完成 Tool 注册 + DSL 导入？

---

## 四、P1 探索课题

### 4.1 多门店配置方案

**问题：** 5 家电竞馆的价格、活动、设施可能不同。Agent 如何区分？

```mermaid
flowchart TB
    subgraph 方案1["方案1: 每店一个 Chatflow"]
        S1A["Store A\nChatflow"] --> S1K["Store A\n知识库"]
        S1B["Store B\nChatflow"] --> S1L["Store B\n知识库"]
    end

    subgraph 方案2["方案2: 一个 Chatflow + 门店变量"]
        S2A["统一 Chatflow"] --> S2V{"门店参数\n(store_id)"}
        S2V --> S2K["对应门店\n知识库"]
    end

    subgraph 方案3["方案3: 一个 Chatflow + 门店知识库合并"]
        S3A["统一 Chatflow"] --> S3K["合并知识库\n(含门店标签)"]
    end

    style 方案1 fill:#ff6b6b,color:#fff
    style 方案2 fill:#4dabf7,color:#fff
    style 方案3 fill:#69db7c,color:#000
```

**需要探索的问题：**

- [ ] Dify 知识库是否支持按 metadata（如 store_id）过滤检索结果？
- [ ] Chatflow 的 `inputs` 变量能否在前端自动注入门店信息？
- [ ] 一个 Dify 实例运行多个 Chatflow 的性能影响？

---

### 4.2 模型升级路径

**问题：** qwen2.5:7b 存在已知限制（中英混杂、复杂推理弱），需要评估升级路径。

| 模型 | 大小 | 优点 | 缺点 | 适用场景 |
|------|------|------|------|----------|
| qwen2.5:7b | 4.7GB | 免费、低延迟 | 中英混杂、ReAct 不可用 | MVP 阶段 |
| qwen2.5:14b | ~9GB | 质量明显提升 | 需要 16GB+ 显存 | 有 RTX 4060 的电竞馆 |
| qwen2.5:32b | ~20GB | 接近商用质量 | 需要 24GB+ 显存 | 高配服务器 |
| 通义千问 API | 云端 | 最高质量 | 有成本、需要外网 | Fallback |

**需要探索的问题：**

- [ ] 电竞馆服务器的 GPU 配置确认后，评估能跑哪个模型
- [ ] qwen2.5:14b 在同样 16 条测试用例下的通过率和响应时间
- [ ] Dify 是否支持按意图路由到不同模型？（简单问题用 7b，复杂问题用 14b/云端）
- [ ] 混合模型路由的延迟影响

---

### 4.3 Agent 错误处理与兜底

**问题：** 当前 Chatflow 没有错误处理，Tool 调用失败时用户看到什么？

```mermaid
flowchart TB
    A["用户提问"] --> B["意图分类"]
    B --> C["Agent 调用 Tool"]
    C --> D{"Tool 返回\n正常?"}
    D -->|"✅ 正常"| E["格式化回复"]
    D -->|"❌ 超时"| F["?? 当前无处理"]
    D -->|"❌ 500错误"| F
    D -->|"❌ 网络不通"| F

    F -->|"需要探索"| G["兜底回复:\n'抱歉，系统暂时繁忙\n请稍后再试或联系前台'"]

    style F fill:#ff6b6b,color:#fff
    style G fill:#69db7c,color:#000
```

**需要探索的问题：**

- [ ] Dify Agent 节点 Tool 调用失败时，默认行为是什么？（报错？空回复？幻觉？）
- [ ] Chatflow 是否支持 try-catch 类似的错误分支？
- [ ] Agent 节点的 `maximum_iterations` = 5，达到上限后的行为？
- [ ] 是否需要在 Adapter 层统一做错误包装，返回用户友好的错误消息？

---

### 4.4 参数提取增强

**问题：** card_id 和 machine_id 的提取完全依赖 LLM 理解，准确率受模型能力限制。

**当前方式：**
```
用户: "卡号CARD001查余额" → LLM 从文本中提取 card_id=CARD001 → 调用 Tool
```

**增强方案：** 在 Agent 节点前加 Code 节点，用正则预提取参数。

```mermaid
flowchart LR
    A["用户输入"] --> B["意图分类"]
    B --> C["Code 节点\n正则提取参数"]
    C --> D["Agent 节点\n(已有参数则直接用)"]

    style C fill:#ffa94d,color:#000
```

**Code 节点示例：**

```python
import re

def main(query: str) -> dict:
    # 提取卡号: CARD001, C001, 卡号001
    card_match = re.search(r'(?:CARD|C|卡号)(\d+)', query, re.IGNORECASE)
    card_id = f"CARD{card_match.group(1)}" if card_match else ""

    # 提取机器号: PC003, 电脑003
    machine_match = re.search(r'(?:PC|电脑)(\d+)', query, re.IGNORECASE)
    machine_id = f"PC{machine_match.group(1)}" if machine_match else ""

    return {
        "card_id": card_id,
        "machine_id": machine_id,
        "original_query": query
    }
```

**需要探索的问题：**

- [ ] Dify Code 节点的输出变量如何传递给下游 Agent 节点？
- [ ] Code 节点提取到参数后，Agent Prompt 如何引用这些变量？
- [ ] 如果正则没匹配到，Agent 是否仍能自行从对话中提取？

---

## 五、探索优先级与行动计划

```mermaid
gantt
    title Agent 开发前置探索计划
    dateFormat  YYYY-MM-DD
    axisFormat  %m/%d

    section P0 必须探索
    多轮对话上下文验证          :crit, e1, 2026-03-25, 1d
    Tool 接入流程标准化          :crit, e2, 2026-03-25, 1d
    真实API对接模式验证(需等API文档) :crit, e3, 2026-03-26, 2d

    section P1 应该探索
    Agent 错误处理与兜底         :e4, 2026-03-26, 1d
    模型升级评估(14b测试)        :e5, 2026-03-27, 1d
    多门店配置预研               :e6, 2026-03-27, 1d

    section P2 可以探索
    参数提取 Code 节点           :e7, 2026-03-28, 1d
```

### 可立即执行的探索（不依赖外部信息）

| # | 课题 | 方法 | 预期产出 |
|---|------|------|----------|
| 1 | 多轮对话上下文 | 扩展 test-v4.py，用同一 conversation_id 连续发送 | 验证报告：上下文是否保持 |
| 2 | Tool 接入标准化 | 新增一个测试 Tool（如 health_check），走完全流程 | 标准 SOP 文档 |
| 3 | Agent 错误处理 | 关掉 Mock API，观察 Agent 行为 | 错误行为记录 + 兜底方案 |
| 4 | 模型升级评估 | `ollama pull qwen2.5:14b`，跑 16 条测试 | 对比表：通过率/延迟/质量 |
| 5 | DSL 跨环境迁移 | 导出 DSL → 导入新 Dify 实例 → 看 Tool 绑定 | 迁移 SOP |

### 需要等外部信息的探索

| # | 课题 | 阻塞于 | 预计可开始 |
|---|------|--------|-----------|
| 6 | 真实 API 对接 | 8 圈 API 文档 | 文档到手后 1 天 |
| 7 | 多门店配置 | 各店差异信息 | W1 |
| 8 | 无盘系统对接 | 无盘系统型号和 API | W1-W2 |

---

## 六、探索结果记录模板

每个课题探索完成后，按以下格式记录到 `docs/exploration-results/` 目录：

```markdown
# 探索报告: [课题名称]

## 结论（一句话）
[最重要的结论]

## 验证过程
[做了什么、怎么做的]

## 发现
- [发现1]
- [发现2]

## 对开发计划的影响
[是否需要调整架构/排期]

## 后续行动
- [ ] [action item 1]
- [ ] [action item 2]
```
