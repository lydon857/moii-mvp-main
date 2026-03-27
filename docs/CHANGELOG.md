# 8PClaw 版本演进记录

> 每个版本包含：技术栈、架构、实现效果、测试报告、对应文件。

---

## v7.0 — 类人对话 + 跨店记忆 + PostgreSQL 数据联动

**日期:** 2026-03-27 | **状态:** 当前版本

### 技术栈
| 组件 | 技术 | 说明 |
|------|------|------|
| AI 平台 | Dify 1.13.2 | Chatflow 高级编排 |
| 主模型 | DeepSeek Chat（云端） | 意图分类 + Agent 推理 |
| 备用模型 | Ollama + Qwen2.5:7b（本地） | 知识库 Embedding + 降级推理 |
| 数据库 | PostgreSQL 15 + pgvector | Mock 数据持久化 + 向量检索预留 |
| 向量库 | Weaviate 1.27 | RAG 知识库检索 |
| 前端 | webapp-conversation (Next.js) | Dify 官方 WebApp fork |
| 容器 | Docker Compose | 15 个默认服务 |

### 架构
```
意图分类器 → 路由器(5路) → 执行器
    │              │            │
  Code节点     Classifier    4 Agent + 1 LLM
  (关键词)     (DeepSeek)       │
                            ┌───┴───┐
                          工具调用  知识库RAG
                            │
                    ┌───────┼───────┬───────┐
                 billing  maintenance  menu  memory
                 (PG×5表)  (PG×2表)  (PG×2表) (PG×3表)
```

### 实现效果
| 能力 | 效果 |
|------|------|
| 类人对话 | 人格"小八"，口语化，"你卡里还有30块5~" |
| 先聊再推荐 | 游戏推荐先追问人数/时长/类型，不甩列表 |
| 故障分级 | 轻微→引导自查，严重→直接报障 |
| 跨服务联动 | 点可乐→余额真的少6块→消费记录多一条 |
| 多轮记忆 | 8轮对话卡号/机器号不丢失 |
| 跨店记忆 | memory 服务存储用户画像（预留） |
| 知识库 | 150款游戏 + 108条FAQ + 场景化推荐 |

### 测试报告
- **63 条用例，95.2% 通过**
- 单轮 13/13 | 多轮 44/46 | 风格 4/4
- 最长多轮：8 轮完整用户旅程（进店→开黑→点单→报障→宵夜→结算）
- 详细报告: [v7-test-report.md](exploration-results/v7-test-report.md)
- 测试脚本: [test_v7_api.py](../scripts/test_v7_api.py)

### 对应文件
| 文件 | 路径 |
|------|------|
| DSL | `chatflow-dsl/8PClaw-v7-memory.yml` |
| docker-compose | `docker-compose.yaml`（15 个默认服务） |
| Mock API | `mock-api-billing/` `mock-api-maintenance/` `mock-api-menu/` `mock-api-memory/` |
| 知识库 | `knowledge-base/game/`(11文件) + `knowledge-base/faq/`(13文件) |
| 部署指南 | `docs/mvp-deployment-guide.md` |
| API Key | `app-fiMCvvR5V9CO91jyRv6oPd9Y` |

### 已知问题
| 问题 | 优先级 |
|------|--------|
| 多轮中"不花钱"被分到 FAQ 而非游戏 | P1 |
| 跨 Agent 无法传递推断的人数信息 | P2 |
| DeepSeek 云端延迟 ~10s | 中 |

---

## v6.1 — 多源参数合并 + 空值防护 + VA 统一保存

**日期:** 2026-03-26 | **状态:** 稳定版（可回退）

### 技术栈
| 组件 | 技术 |
|------|------|
| AI 平台 | Dify 1.13.2 |
| 模型 | DeepSeek Chat + Ollama Qwen2.5:7b |
| 数据库 | 无（Mock API 内存硬编码） |
| 前端 | webapp-conversation |

### 架构
```
Start → Code(关键词+参数提取) → Classifier(5类)
  → 计费Agent / 运维Agent / 点单Agent / 游戏KB→LLM / FAQ KB→Agent
  → Answer → VA(保存 card_id/machine_id/last_intent)
```

### 实现效果
| 能力 | 效果 |
|------|------|
| 5 类意图分类 | 计费/运维/点单/游戏/FAQ |
| 多轮参数保持 | card_id/machine_id 跨轮复用 |
| 空值防护 | 绝不用空字符串调工具 |
| summary 防幻觉 | Agent 必须基于工具返回的 summary 回答 |
| 追问检测 | 上一轮意图延续 |

### v6.1 解决的 v6 问题
| 问题 | v6 | v6.1 修复 |
|------|-----|----------|
| 空值调用 | Agent 用空 card_id 调 API 失败 | 条件判断：非空→用，为空→询问 |
| 多轮记忆丢失 | Turn 2+ card_id 偶尔丢 | effective_card_id 保存，不覆盖 |
| 参数提取 | 无法从用户消息提取卡号 | 正则 CARD\d+ 自动提取 |

### 测试报告
- **34 条用例，100% 通过**
- 详细报告: [v6-enhanced-test.md](exploration-results/v6-enhanced-test.md)

### 对应文件
| 文件 | 路径 |
|------|------|
| DSL | `chatflow-dsl/8PClaw-v6-enhanced.yml` |
| Mock API | 内存硬编码版（已被 v7 PostgreSQL 版覆盖） |

---

## v5 — summary 防幻觉 + DeepSeek 验证

**日期:** 2026-03-24 | **状态:** 归档

### 技术栈
| 组件 | 技术 |
|------|------|
| 模型 | DeepSeek Chat + Ollama Qwen2.5:7b |
| 适配器 | dify2openai（LobeChat 用，后停用） |

### 架构
```
Start → Classifier → Agent(billing/fault/food) / KB→LLM(game/faq)
```

### 实现效果
- summary 字段防幻觉：Agent 只能用工具返回的 summary 内容
- DeepSeek 云端模型验证：57 条测试 98.2% 通过
- 多轮对话上下文探索：验证 conversation_id 保持机制

### 测试报告
- DeepSeek 模型: [deepseek-model-test.md](exploration-results/deepseek-model-test.md) — 57 条 98.2%
- 多轮探索: [multiturn-context.md](exploration-results/multiturn-context.md)

### 对应文件
| 文件 | 路径 |
|------|------|
| DSL | `chatflow-dsl/8PClaw-chatflow-v5.yml` |
| DSL (DeepSeek版) | `chatflow-dsl/8PClaw-v5-deepseek.yml` |

---

## v4 — 多 Agent 编排

**日期:** 2026-03-22 | **状态:** 归档

### 实现效果
- 首次实现意图分类 + 多 Agent 路由
- 3 个 Mock API 服务（billing/maintenance/menu）
- 单轮测试 16 条通过

### 对应文件
| 文件 | 路径 |
|------|------|
| DSL | `chatflow-dsl/8claw-chatflowv4.yml` |
| 测试 | `archive/8claw-v4-tech-report.md` |

---

## v1-v3 — 早期探索

**日期:** 2026-03-20~21 | **状态:** 归档

| 版本 | DSL 文件 | 说明 |
|------|---------|------|
| v1 (Agent) | `8claw-agent.yml` | 单 Agent 模式，无 Chatflow |
| v1 (Chatflow) | `8claw-chatflow.yml` | 首个 Chatflow，8 节点 |
| v2 | `8claw-chatflowv2.yml` | 动态参数提取，10 节点 |
| v3 | `8claw-chatflowv3.yml` | 节点扩展，14 节点 |

---

## 版本演进总览

```
v1 (Agent)     单 Agent，无路由
    ↓
v1 (Chatflow)  首个 Chatflow，8 节点
    ↓
v2             动态参数提取
    ↓
v3             节点扩展
    ↓
v4             多 Agent 编排 + 3 Mock API          16 条 100%
    ↓
v5             summary 防幻觉 + DeepSeek            57 条 98.2%
    ↓
v6.1           多源参数合并 + 空值防护 + VA          34 条 100%
    ↓
v7.0 ← 当前    类人对话 + PostgreSQL + 跨店记忆      63 条 95.2%
```
