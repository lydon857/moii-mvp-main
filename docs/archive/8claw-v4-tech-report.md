# 8claw MVP — 技术验证报告

> **版本:** v4.0 | **日期:** 2026-03-24 | **测试通过率:** 100% (16/16)

---

## 1. 项目概述

8claw 是一款基于 AI 的电竞馆智能助手，通过自然语言对话为电竞馆顾客提供计费查询、故障报障、商品点单、游戏推荐和常见问答等服务。

本报告记录了 v4 版本（Dify Chatflow 多 Agent 架构）的技术验证结果。

---

## 2. 技术架构

### 2.1 技术栈

| 组件 | 技术方案 | 说明 |
|------|----------|------|
| LLM 模型 | qwen2.5:7b (Ollama) | 本地部署，零成本 |
| 编排引擎 | Dify v0.6.0 Chatflow | 14个节点，13条边 |
| Agent 策略 | hjlarry/agent FunctionCalling | 替代 ReAct，适配 7b 模型 |
| API 工具 | FastAPI Mock Server | 8个 OpenAPI 接口 |
| 知识库 | Dify Knowledge Retrieval | 游戏 KB + FAQ KB |
| 部署方式 | Docker Compose | Dify + Ollama + Mock API |

### 2.2 流程架构

```
用户输入 → 意图分类器 (5类) → 对应 Agent/LLM → Answer 节点
```

| 意图 | 节点类型 | 工具 | 知识库 | 状态 |
|------|----------|------|--------|------|
| 计费查询 | Agent (FunctionCalling) | balance_query, consume_records, package_query | - | ✅ 通过 |
| 故障报障 | Agent (FunctionCalling) | report_issue, machine_status, machine_restart | - | ✅ 通过 |
| 商品点单 | Agent (FunctionCalling) | product_list, hot_products | - | ✅ 通过 |
| 游戏推荐 | LLM 节点 | - | 游戏 KB | ✅ 通过 |
| FAQ/闲聊 | Agent (FunctionCalling) | package_query | FAQ KB | ✅ 通过 |

### 2.3 API 工具清单

| 接口 | 用途 | 所属 Agent |
|------|------|-----------|
| balance_query | 查询会员卡余额 | 计费 Agent |
| consume_records | 查询消费记录 | 计费 Agent |
| package_query | 查询套餐/收费标准 | 计费 Agent, FAQ Agent |
| report_issue | 提交故障工单 | 运维 Agent |
| machine_status | 查询机器状态 | 运维 Agent |
| machine_restart | 远程重启机器 | 运维 Agent |
| product_list | 查询商品列表 | 点单 Agent |
| hot_products | 查询热销商品 | 点单 Agent |

---

## 3. 关键技术决策

### 3.1 Agent 策略选型：ReAct vs FunctionCalling

| 对比项 | ReAct (弃用) | FunctionCalling (采用) |
|--------|-------------|----------------------|
| 插件 | junjiem/mcp_see_agent:0.2.4 | hjlarry/agent:0.0.1 |
| 原理 | Thought→Action→Observation 链 | 模型直接输出 tool_call JSON |
| 7b 兼容性 | ❌ 无法生成 Final Answer | ✅ 正常工作 |
| 工具调用 | ✅ 能调用但无法格式化结果 | ✅ 调用+格式化均正常 |

**结论:** 7b 级别模型必须使用 FunctionCalling 策略，ReAct 需要更大参数量的模型。

### 3.2 无工具场景处理

游戏推荐场景不需要工具调用，但 FunctionCalling 策略的 Agent 节点必须有工具列表。

**解决方案:** 将游戏推荐节点从 Agent 改为 LLM 节点，通过 `{{#context#}}` 变量注入知识库检索结果。

### 3.3 MCP 配置注意事项

`mcp_servers_config` 参数必须为 `"{}"` (空 JSON 对象字符串)，而非 `""` (空字符串)。空字符串会导致插件回退到默认配置，尝试连接不存在的 MCP Server。

### 3.4 意图分类优化

通用价格咨询（"多少钱一小时"、"包夜多少钱"）被错误分类到计费查询。

**解决方案:** 在分类器 instruction 中明确：计费查询必须涉及个人卡号，不带卡号的价格咨询归入 FAQ。

---

## 4. 自动化测试结果

通过 Dify Chat API (blocking 模式) 批量运行 16 条测试用例，覆盖全部 5 个意图路由。

### 4.1 测试总览

| 总用例 | 通过 | 失败 | 通过率 |
|--------|------|------|--------|
| **16** | **16** | **0** | **100%** |

### 4.2 测试用例明细

| # | 分类 | 测试输入 | 关键结果 | 状态 |
|---|------|----------|----------|------|
| 1 | 计费 | 卡号CARD001，查一下余额 | 余额 50.5 元，用户名 测试用户 | ✅ |
| 2 | 计费 | CARD002的消费记录 | 返回 3 条记录，含时间/金额 | ✅ |
| 3 | 运维 | PC003电脑蓝屏了 | 直接调用 report_issue，返回工单号 | ✅ |
| 4 | 运维 | 我的电脑死机了 | 询问机器编号 | ✅ |
| 5 | 点单 | 有什么好吃的推荐？ | 推荐热销商品+价格 | ✅ |
| 6 | 点单 | 看看菜单 | 返回商品列表 | ✅ |
| 7 | 游戏 | 最近有什么好玩的游戏？ | 基于知识库推荐游戏 | ✅ |
| 8 | 游戏 | 推荐几个FPS游戏 | 推荐多款FPS游戏+配置建议 | ✅ |
| 9 | FAQ | WiFi密码是多少 | 返回 8claw2024 | ✅ |
| 10 | FAQ | 你们几点关门 | 返回 24小时营业 | ✅ |
| 11 | FAQ | 电竞馆在哪里 | 返回 XX路XX号 | ✅ |
| 12 | FAQ-工具 | 包夜多少钱 | 调用 package_query，30元/晚 | ✅ |
| 13 | FAQ-工具 | 上网多少钱一小时 | 调用 package_query，5元/小时 | ✅ |
| 14 | FAQ-工具 | 有什么充值套餐 | 调用 package_query，返回套餐列表 | ✅ |
| 15 | 边界 | VIP区和普通区价格分别多少 | 返回两个区域价格 | ✅ |
| 16 | 边界 | 充100送多少 | 返回充100送20 | ✅ |

---

## 5. 踩坑记录与解决方案

| # | 问题 | 原因 | 解决方案 |
|---|------|------|----------|
| 1 | No model found for '' | Agent 节点 model 格式错误，缺少 model_type 和 type 字段 | 添加 model_type: llm、type: model-selector |
| 2 | tool package_query not found | OpenAPI schema 缺少 package_query 端点定义 | 在 dify-tools-openapi.json 中补充端点 |
| 3 | MCP Server connection refused | mcp_servers_config 为空字符串，插件回退默认配置 | 改为 "{}" (空 JSON 对象) |
| 4 | ReAct 无法生成 Final Answer | qwen2.5:7b 模型太小，无法维持 ReAct 链 | 换用 FunctionCalling 策略 |
| 5 | 意图分类不准（价格→计费） | 分类器 instruction 未明确区分个人查询vs通用咨询 | 重写 instruction，强调卡号判断规则 |
| 6 | FAQ Agent 反复要卡号 | 7b 模型未遵循"传 default"指令 | 加强 prompt 语气，禁止询问卡号 |
| 7 | 运维 Agent 未识别 PC003 | prompt 未明确说明如何提取机器编号 | 添加"PC开头即为 machine_id"规则 |

---

## 6. 项目文件清单

| 文件路径 | 说明 |
|----------|------|
| `dify/dsl/8claw-chatflowv4.yml` | v4 Chatflow DSL 主文件 |
| `mock-api/main.py` | FastAPI Mock 服务器 |
| `mock-api/dify-tools-openapi.json` | API 工具 OpenAPI Schema |
| `test-v4.py` | 自动化测试脚本 (Python) |
| `test-v4.sh` | 自动化测试脚本 (Bash) |
| `docker-compose.yaml` | Docker 编排配置 |

---

## 7. 已知限制

- **中英文混杂:** qwen2.5:7b 偶尔在回答中夹杂英文片段，已通过 prompt 约束缓解，升级更大模型可彻底解决
- **参数提取依赖 LLM:** card_id 和 machine_id 的提取完全依赖 LLM 理解，可考虑在 Agent 前加 Code 节点用正则提取
- **知识库内容有限:** 游戏库和 FAQ 库数据为演示数据，生产环境需要丰富

---

## 8. 下一步计划

1. **LobeChat 客户端开发** — 搭建电竞馆风格的前端界面，对接 Dify Chat API
2. **模型升级评估** — 测试更大参数模型，解决中英混杂问题
3. **知识库内容完善** — 丰富游戏库和 FAQ 库的数据
4. **参数提取节点** — 在计费/运维 Agent 前加 Code 节点提取 card_id / machine_id
5. **生产环境部署** — 替换 Mock API 为真实后端服务
