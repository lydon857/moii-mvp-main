# 8PClaw 文档索引

> 最后更新: 2026-03-27

---

## 一、版本发布记录

### v7.0（当前版本）— 类人对话 + 跨店记忆 + PostgreSQL 数据联动

| 文件 | 说明 |
|------|------|
| DSL: [`8PClaw-v7-memory.yml`](../chatflow-dsl/8PClaw-v7-memory.yml) | 意图分类器 → 路由器(5路) → 执行器(4 Agent + 1 LLM) + memory 工具 |
| docker-compose: 15 个默认服务 | Dify 核心 + PostgreSQL + Weaviate + Mock API ×4(全部 PostgreSQL 化) |
| 测试: [v7-test-report.md](exploration-results/v7-test-report.md) | **63 条用例，95.2% 通过**，含 8 轮长对话记忆验证 |
| 测试脚本: [`test_v7_api.py`](../scripts/test_v7_api.py) | 单轮 13 条 + 多轮 46 条 + 风格 4 条 |
| 部署指南: [mvp-deployment-guide.md](mvp-deployment-guide.md) | 11 步完整部署（含插件安装 + provider_name 替换） |

**v7 新增能力：**
- 人格"小八"：类人对话，先聊再推荐
- 跨店记忆服务（mock-api-memory + PostgreSQL + pgvector）
- 4 个 Mock API 全部 PostgreSQL 化，跨服务数据联动（点单真扣余额）
- 知识库 150 款游戏 + 108 条 FAQ + frontmatter 元数据
- 场景化推荐（开黑/solo/情侣/通宵/碎片时间）

**v7 docker-compose 服务清单：**
| 服务 | 端口 | 数据源 |
|------|------|--------|
| Dify API/Web/Worker | 80 | — |
| db_postgres | 5432 | 主数据库 + pgvector |
| redis | 6379 | 缓存 |
| weaviate | 8080(内部) | 向量检索(RAG) |
| mock-api-billing | 8001 | PostgreSQL(pclaw_users/consumption/sessions/packages/coupons) |
| mock-api-maintenance | 8002 | PostgreSQL(pclaw_machines/pclaw_tickets) |
| mock-api-menu | 8003 | PostgreSQL(pclaw_products/pclaw_orders) + 跨库写 billing |
| mock-api-memory | 8004 | PostgreSQL(pclaw_user_profiles/actions/summaries) |

---

### v6.1（稳定版）— 多源参数合并 + 空值防护

| 文件 | 说明 |
|------|------|
| DSL: [`8PClaw-v6-enhanced.yml`](../chatflow-dsl/8PClaw-v6-enhanced.yml) | Code 关键词预判 + Classifier + 5 Agent/LLM |
| docker-compose: 13 个默认服务 | Dify 核心 + Mock API ×3(内存硬编码) |
| 测试: [v6-enhanced-test.md](exploration-results/v6-enhanced-test.md) | **34 条用例，100% 通过** |

**v6 vs v7 差异：**
| 维度 | v6.1 | v7.0 |
|------|------|------|
| Mock 数据 | 内存硬编码 | PostgreSQL 持久化 |
| 跨服务联动 | ❌ | ✅ 点单扣余额 |
| 对话风格 | 客服机器人 | 类人(小八) |
| 用户记忆 | ❌ | ✅ memory 服务 |
| 知识库 | 22 游戏 + 30 FAQ | 150 游戏 + 108 FAQ |

---

### v5（早期版本）

| 文件 | 说明 |
|------|------|
| DSL: [`8PClaw-chatflow-v5.yml`](../chatflow-dsl/8PClaw-chatflow-v5.yml) | summary 防幻觉 + 多轮参数 |
| DSL: [`8PClaw-v5-deepseek.yml`](../chatflow-dsl/8PClaw-v5-deepseek.yml) | DeepSeek 模型 + ConvVar |
| 测试: [deepseek-model-test.md](exploration-results/deepseek-model-test.md) | 57 条测试，98.2% 通过 |
| 测试: [multiturn-context.md](exploration-results/multiturn-context.md) | 多轮对话探索报告 |

### v1-v4（归档）

| 文件 | 说明 |
|------|------|
| [`8claw-agent.yml`](../chatflow-dsl/8claw-agent.yml) | v1 Agent 模式 |
| [`8claw-chatflow.yml`](../chatflow-dsl/8claw-chatflow.yml) | v1 Chatflow |
| [`8claw-chatflowv2.yml`](../chatflow-dsl/8claw-chatflowv2.yml) | v2 动态参数 |
| [`8claw-chatflowv3.yml`](../chatflow-dsl/8claw-chatflowv3.yml) | v3 扩展节点 |
| [`8claw-chatflowv4.yml`](../chatflow-dsl/8claw-chatflowv4.yml) | v4 多 Agent |
| 测试: [archive/8claw-v4-tech-report.md](archive/8claw-v4-tech-report.md) | v4 技术验证报告 |

---

## 二、API 对接文档

| 文档 | 说明 | 状态 |
|------|------|------|
| [billing-api-requirements.md](billing-api-requirements.md) | 计费系统 4 个接口需求（给 8 圈方） | ✅ 已发 |
| [external-requirements.md](external-requirements.md) | 外部需求清单（P0/P1/P2） | 跟进中 |
| [kb-template-coupon.md](kb-template-coupon.md) | 业务场景模板：团购核销 | ✅ 给 8 圈沟通用 |
| [kb-template-recharge.md](kb-template-recharge.md) | 业务场景模板：充值与包时 | ✅ 给 8 圈沟通用 |

---

## 三、开发规范

| 文档 | 说明 |
|------|------|
| [skill-development-guide.md](skill-development-guide.md) | Skill 标准流程 + 模板 + operationId 总表 |
| [adapter-development-guide.md](adapter-development-guide.md) | Mock → 真实 API 对接指南 |
| [intent-enhancement-guide.md](intent-enhancement-guide.md) | 意图分类增强：Code 节点 + ConvVar |
| [github-collaboration-guide.md](github-collaboration-guide.md) | 分支策略、PR 流程 |

---

## 四、架构与部署

| 文档 | 说明 | 状态 |
|------|------|------|
| [mvp-deployment-guide.md](mvp-deployment-guide.md) | **v7 部署指南（11步）** | ✅ 当前使用 |
| [architecture-roadmap.md](architecture-roadmap.md) | 架构演进：MVP → V2 → V3 | 架构基准 |
| [server-deployment-guide.md](server-deployment-guide.md) | 本地服务器部署方案 | 参考 |
| [cloud-deployment-guide.md](cloud-deployment-guide.md) | 云端部署方案（备选） | 参考 |

---

## 五、框架选型（参考）

| 文档 | 说明 |
|------|------|
| [framework-comparison.md](framework-comparison.md) | Python 编排框架对比 |
| [framework-comparison-go.md](framework-comparison-go.md) | Go 编排框架对比 |

---

## 六、项目规划

| 文档 | 说明 |
|------|------|
| [mvp-task-plan.md](mvp-task-plan.md) | W1-W3 任务清单 |
| [w0-checkpoint-report.md](w0-checkpoint-report.md) | W0 完成情况汇报 |

---

## 已归档

| 文档 | 被覆盖于 |
|------|---------|
| [archive/8claw-dev-plan.md](archive/8claw-dev-plan.md) | → mvp-task-plan.md |
| [archive/8claw-v4-tech-report.md](archive/8claw-v4-tech-report.md) | → v6/v7 测试报告 |
| [archive/agent-dev-exploration.md](archive/agent-dev-exploration.md) | → 各版本测试报告 |
| [archive/product-leader-playbook.md](archive/product-leader-playbook.md) | → mvp-task-plan.md |
