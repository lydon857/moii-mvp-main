# 8claw MVP — W0 检查点汇报

> **日期:** 2026-03-25 | **汇报人:** 邓晖（Tech Lead）
>
> **W0 检查点:** 3月28日 — Dify+LobeChat+Ollama 跑通、8圈API可调、新人到岗

---

## 一、我的 W0 任务完成情况

### 1.1 Dify + Ollama 本地环境 ✅ 已完成

- Docker Compose 部署全部 Dify 服务（API、Web、Worker、PostgreSQL、Redis、Weaviate、Sandbox 等 12 个容器）
- Ollama 本地运行 qwen2.5:7b 模型
- Dify 成功接入 Ollama，可正常对话

### 1.2 Dify Custom Tool 机制验证 ✅ 已完成

- 编写 FastAPI Mock API，模拟 8 圈计费、无盘系统、菜单商品 3 个系统
- 通过 OpenAPI Schema 导入 Dify Custom Tool
- Chatflow v4 架构搭建完成并通过自动化测试（16/16）

---

## 二、技术验证成果

### 2.1 Chatflow v4 架构

```
用户输入 → 意图分类器（5类） → 对应 Agent/LLM → 回复
              │
              ├── cls_billing → 计费 Agent（3个Tool）→ 计费回复
              ├── cls_fault   → 运维 Agent（3个Tool）→ 运维回复
              ├── cls_food    → 点单 Agent（3个Tool）→ 点单回复
              ├── cls_game    → 知识库检索 → 游戏 LLM → 游戏回复
              └── cls_faq     → 知识库检索 → FAQ Agent（1个Tool）→ FAQ回复
```

- **14 个节点，13 条边**
- **5 类意图分类**，准确率高（含边界 case）
- **Agent 策略:** FunctionCalling（hjlarry/agent:0.0.1），弃用 ReAct（qwen2.5:7b 无法维持思维链）

### 2.2 Mock API 服务（已拆分为 3 个独立服务）

| 服务 | 端口 | 对接系统 | operationId |
|------|------|---------|-------------|
| mock-api-billing | :8001 | 8 圈计费 | `balance_query`, `consume_records`, `package_query` |
| mock-api-maintenance | :8002 | 无盘系统 | `machine_status`, `report_issue`, `machine_restart` |
| mock-api-menu | :8003 | 收银/菜单 | `product_list`, `hot_products`, `create_order` |

拆分原因：真实环境中 3 个系统的 URL、鉴权方式不同，需要独立配置和替换。

### 2.3 自动化测试

- `test-v4.py` — 16 条单轮测试，覆盖 5 个 Skill + 边界 case
- `test-multiturn.py` — 5 场景 20 轮多轮对话测试

### 2.4 知识库

- 游戏知识库：5 类（FPS、MOBA、RPG、竞速体育、热门网游）
- FAQ 知识库：5 类（价格、设施、活动、服务、规则）
- 已上传 Dify 并验证检索效果

---

## 三、关键技术决策

| 决策 | 结论 | 原因 |
|------|------|------|
| Agent 策略 | FunctionCalling，弃用 ReAct | qwen2.5:7b 无法维持 ReAct 思维链 |
| 游戏推荐节点 | LLM 节点，非 Agent 节点 | 不需要工具调用，用 `{{#context#}}` 注入知识库 |
| MCP 配置 | `mcp_servers_config = "{}"` | 空字符串会导致插件回退默认配置 |
| Mock API 拆分 | 3 个独立服务 | 真实系统独立部署，需独立替换 |
| 意图分类规则 | 不带卡号的价格咨询 → FAQ | 需在 instruction 中明确规则 |

---

## 四、发现的问题与风险

### 4.1 已发现问题及修复情况

| 问题 | 严重程度 | 状态 | 说明 |
|------|---------|------|------|
| 点单 Agent 工具调用报错 | 🔴 高 | ✅ 已修复 | 详见 4.1.1 |
| Agent 幻觉（编造数据） | 🔴 高 | ✅ 已修复 | 详见 4.1.2 |
| FAQ Agent 套餐查询行为 | 🟡 中 | ✅ 已修复 | prompt 强化 + `package_query` card_id 固定填 "default" |
| 运维 Agent 编造工单号 | 🟡 中 | ✅ 已修复 | 同 4.1.2 方案解决 |
| Agent 不记忆多轮参数 | 🟡 中 | 已记录 | 7b 模型不会从对话历史中提取之前的 card_id / machine_id，MVP 阶段接受反问 |
| tool_call JSON 泄露 | 🟡 中 | ⚠️ 偶发 | prompt 已加约束，但 7b 模型偶尔仍会泄露，不影响功能 |
| DSL UUID 不可移植 | 🟡 中 | 已记录 | `provider_name` 是环境相关的 UUID，换环境需重新配置 |

#### 4.1.1 点单 Agent 工具调用报错 — 根因与修复

**现象：** 用户问"有什么好吃的推荐"时，Dify 返回 HTTP 400 ValidationError。

**根因（共 3 个）：**

1. **`hjlarry/agent:0.0.1` 插件不支持 `array` 类型参数** — `create_order` 的 `items` 定义为 `array`，插件在初始化时解析全部 Tool，碰到 `array` 就崩溃，导致同一 Agent 下的所有工具都无法调用
2. **FastAPI 路由冲突** — `/api/products/{category}` 会吞掉 `/api/products/hot/{category}` 的 `hot` 路径段
3. **所有工具必须有必填参数** — 插件对零参数工具的处理存在 bug

**修复措施：**

| 修复项 | 变更 | 文件 |
|--------|------|------|
| `create_order` items 类型 | `array` → `string`，API 端用正则解析 `"泡面x1,可乐x2"` 格式 | `mock-api-menu/main.py`, `openapi.json` |
| 路由路径重构 | `/api/products/` → `/api/menu/list/` 和 `/api/menu/hot/` 消除冲突 | `mock-api-menu/main.py`, `openapi.json` |
| 参数改为必填 | `category` 设为 required path 参数 | `openapi.json` |
| Agent prompt 强化 | 补充下单流程 + 防幻觉规则 | DSL |
| 意图分类器优化 | 增加"菜单、吃的、喝的、下单"等关键词到商品餐饮类 | DSL |

**验证结果：** 点单 Agent 工具调用恢复正常，`product_list`、`hot_products`、`create_order` 三个工具均可成功调用。

**经验总结：** `hjlarry/agent:0.0.1` FunctionCalling 插件的参数类型限制：
- ✅ 支持：`string`, `number`, `boolean`
- ❌ 不支持：`array`, `object`
- 后续新增 Tool 时，所有参数必须用基础类型，复杂结构用 `string` + JSON/自然语言格式传递

#### 4.1.2 Agent 幻觉（编造数据） — 根因与修复

**现象：** Agent 调用 Tool 成功并收到正确数据，但回复中仍然编造不存在的商品、价格、工单号。

**根因：** qwen2.5:7b 模型的指令遵从能力有限。在 FunctionCalling 流程中，模型会在工具返回结果之前就开始生成文本，导致使用了训练数据中的"常识"而非 Tool 返回的真实数据。

**修复方案 — API 返回值增加 `summary` 字段：**

在所有 Mock API 的返回值中新增 `summary` 字段，包含可直接输出的自然语言文本。这样模型只需要"复述" `summary` 而不需要自行理解和组织 JSON 数据。

```python
# 修复前：返回纯 JSON，模型需要自己理解
{"products": [{"name": "可乐", "price": 6.0}, ...]}

# 修复后：增加 summary，模型直接引用
{
    "summary": "热销商品推荐：可乐 6.0元（饮料）、红牛 10.0元（饮料）、泡面 8.0元（食品）、薯片 8.0元（零食）",
    "products": [{"name": "可乐", "price": 6.0}, ...]
}
```

同时在 Agent prompt 中增加强约束：
- "在工具返回结果之前，绝对不要提及任何商品/价格/工单号"
- "必须逐字引用 summary 中的数据，不准添加 summary 中没有的信息"

**已修改的文件：**

| 文件 | 变更 |
|------|------|
| `mock-api-billing/main.py` | 3 个接口增加 `summary` 字段 |
| `mock-api-maintenance/main.py` | 3 个接口增加 `summary` 字段 |
| `mock-api-menu/main.py` | 2 个查询接口增加 `summary` 字段 |
| `dify/dsl/8claw-chatflowv4.yml` | 计费、运维、点单 3 个 Agent prompt 全部更新 |

**验证结果（全部通过）：**

| Skill | 测试问题 | 回复数据 | 是否准确 |
|-------|---------|---------|---------|
| 计费查询 | "卡号CARD001，查一下余额" | 余额 50.5 元，用户名测试用户 | ✅ 与 summary 一致 |
| 运维报障 | "PC003电脑蓝屏了" | 工单号 TPC003001，预计30分钟处理 | ✅ 与 summary 一致 |
| 点单推荐 | "有什么好吃的推荐" | 可乐6元、红牛10元、泡面8元、薯片8元 | ✅ 与 summary 一致 |
| FAQ 套餐 | "包夜多少钱" | 30元 | ✅ 正确 |
| 游戏推荐 | "最近有什么好玩的游戏" | 使命召唤、绝地求生等 | ✅ 来自知识库 |

**结论：** `summary` 字段方案有效解决了 qwen2.5:7b 的幻觉问题，后续所有 Tool API 都应遵循此模式。此方案也适用于真实 API 对接时的 Adapter 层。

### 4.2 风险评估

| 风险 | 等级 | 影响 | 应对 |
|------|------|------|------|
| 8 圈 API 文档未到 | 🔴 高 | W1 无法开始真实对接 | 当前 Mock API 可先跑通全流程，API 到手后只改 Adapter 内部 |
| 无盘系统型号不明 | 🟡 中 | 接口可能不通用 | Mock API 已按通用模式设计，到手后适配 |
| qwen2.5:7b 能力受限 | 🟡 中 | 幻觉、参数提取不准 | prompt 强化 + 后续评估 14b 升级 |
| 电竞馆服务器 GPU 配置未知 | 🟡 中 | 可能跑不了更大模型 | MVP 先用 7b，硬件确认后评估 |

---

## 五、产出文档清单

| 文档 | 路径 | 说明 |
|------|------|------|
| 外部需求清单 | `docs/external-requirements.md` | P0/P1/P2 优先级，需外部提供的信息 |
| 产品 Leader 执行手册 | `docs/product-leader-playbook.md` | 规划、知识库、Tool 开发模板 |
| GitHub 协同指南 | `docs/github-collaboration-guide.md` | 团队分支/PR 协作流程 |
| Agent 开发前置探索 | `docs/agent-dev-exploration.md` | 7 个待探索课题 |
| 多轮对话探索报告 | `docs/exploration-results/multiturn-context.md` | 含 API 日志验证 |
| Skill 开发规范 | `docs/skill-development-guide.md` | 标准流程 + 模板 |
| 框架选型对比（Python） | `docs/framework-comparison.md` | 5 方案对比 |
| 框架选型对比（Go） | `docs/framework-comparison-go.md` | Go 方向框架对比 |

---

## 六、W1 准备情况

### 6.1 我的 W1 任务

| 任务 | 准备度 | 阻塞项 |
|------|--------|--------|
| 8 圈计费 Custom Tool API | ✅ Mock 已就绪 | 等 8 圈 API 文档（陈洪印提供） |
| 协助陈洪印接入 Dify | ✅ Skill 开发规范已写 | 无 |

### 6.2 交给团队成员的待办

| 待办 | 负责人 | 优先级 |
|------|--------|--------|
| 8 圈 API 文档获取 + 本地调通 | 陈洪印 | P0 — W1 阻塞项 |
| 5 家电竞馆无盘系统摸底 | 陈洪印 | P0 |
| LobeChat 定制/嵌入验证 | 何建峰 | P0 |
| 新人到岗 + 跑通开发环境 | 肖仕华 | P0 |
| GitHub Projects 看板创建 | 肖仕华(Michael00911) | P1 |
| 产品组 5 个 Skill PRD 草案 | 产品组 | P1 |
| 硬件采购清单发电竞馆 | 陈洪印 | P1 |

---

## 七、W0 检查点判定

| 检查项 | 标准 | 状态 |
|--------|------|------|
| Dify + LobeChat + Ollama 跑通 | docker compose up 能对话 | ⚠️ Dify + Ollama ✅，LobeChat 待何建峰验证 |
| 8 圈 API 可调 | 能查到测试数据 | ⚠️ Mock API 可调，真实 API 等陈洪印 |
| 新人到岗 | 跑通开发环境 | ❓ 待确认 |

**建议：** 邓晖这边的技术验证已超额完成（不仅跑通，还完成了 v4 架构设计、自动化测试、文档体系）。W0 是否通过取决于其他成员的进度。如果 8 圈 API 文档延迟，W1 可以先用 Mock API 跑通全流程，API 到手后只替换 Adapter 内部实现。
