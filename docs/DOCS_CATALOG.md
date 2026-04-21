# 📚 8PClaw 文档完整目录

> 最后更新: 2026-04-02  
> 文档总数: 39 个 Markdown 文件 + 2 个目录

---

## 快速导航

| 快速查询 | 去往 |
|---------|------|
| 🚀 **我要快速部署** | [部署指南](#-部署与运维) |
| 📖 **我要了解产品设计** | [产品设计](#-产品设计与规划) |
| 🏗️ **我要了解技术架构** | [架构文档](#-技术架构与优化) |
| 📝 **我要进行开发** | [开发规范](#-开发规范) |
| 🧪 **我要查看测试报告** | [测试报告](#-测试与验证) |
| 📋 **我要查看项目进度** | [项目管理](#-项目管理与协同) |

---

## 📰 核心文档

| 文件 | 说明 | 更新日期 |
|------|------|---------|
| [README.md](README.md) | **官方索引（原生）** | 2026-03-27 |
| [CHANGELOG.md](CHANGELOG.md) | 版本演进记录 | 2026-03-31 |

---

## 🎯 产品设计与规划

| 文件 | 说明 | 用途 | 优先级 |
|------|------|------|--------|
| [product-ai-design.md](product-design/product-ai-design.md) | **产品 AI 设计方案 v4.2** — 预验尸补强 | PM/产品学习 | ⭐⭐⭐ |
| [product-ai-workplan.md](product-design/product-ai-workplan.md) | **产品 AI 工作计划** — v4.2 方案实施 | 产品规划 | ⭐⭐⭐ |
| [user-system-design.md](product-design/user-system-design.md) | **用户系统设计** — 独立数据库 + 跨店画像 | 数据设计 | ⭐⭐⭐ |
| [progress-report-20260401.md](product-design/progress-report-20260401.md) | **项目进度汇报** — 2026-04-01 | 进度跟踪 | ⭐⭐ |

**适合人群:** PM、产品经理、业务需求方

---

## 🏗️ 技术架构与优化

| 文件 | 说明 | 用途 | 优先级 |
|------|------|------|--------|
| [architecture-roadmap.md](architecture/architecture-roadmap.md) | **架构演进路线图** — MVP → V2 → V3 | 架构决策 | ⭐⭐⭐ |
| [langgraph-optimization.md](architecture/langgraph-optimization.md) | **LangGraph 优化** — 扩展计划 | 性能优化 | ⭐⭐⭐ |
| [optimization-analysis.md](architecture/optimization-analysis.md) | **LangGraph 性能深度分析** | 性能调优 | ⭐⭐ |
| [framework-comparison.md](architecture/framework-comparison.md) | **Python 编排框架对比** — LangChain vs LangGraph | 框架选型 | ⭐ |
| [framework-comparison-go.md](architecture/framework-comparison-go.md) | **Go 编排框架对比** —选型参考 | 框架选型 | ⭐ |
| [voice_proxy_design.md](architecture/voice_proxy_design.md) | **语音代理设计** — STT/TTS provider 插拔 + Redis 缓存 + 限流 | 服务端架构 | ⭐⭐⭐ |
| [phase2_memory_system_v2.md](architecture/phase2_memory_system_v2.md) | **Phase2 记忆系统 v2** — 三表 + 画像 + 事实采集 | 服务端架构 | ⭐⭐ |

**适合人群:** 架构师、技术领导、后端开发

---

## 🚀 部署与运维

| 文件 | 说明 | 状态 | 优先级 |
|------|------|------|--------|
| [mvp-deployment-guide.md](deployment/mvp-deployment-guide.md) | **v7 部署指南（11步）** — 含插件安装 + provider_name 替换 | ✅ 当前使用 | ⭐⭐⭐ |
| [server-deployment-guide.md](deployment/server-deployment-guide.md) | **本地服务器部署方案** — 详细配置指南 | 参考 | ⭐⭐ |
| [cloud-deployment-guide.md](deployment/cloud-deployment-guide.md) | **全云端部署方案** — AWS/阿里云方案 | 备选方案 | ⭐ |

**适合人群:** DevOps、运维、部署负责人

---

## 🔌 API & 系统设计

| 文件 | 说明 | 对接方 | 优先级 |
|------|------|--------|--------|
| [billing-api-requirements.md](api-design/billing-api-requirements.md) | **计费系统 API 需求** — 4 个接口规范 | 8圈 | ⭐⭐⭐ |
| [external-requirements.md](api-design/external-requirements.md) | **外部信息需求清单** — P0/P1/P2 | 外部对接 | ⭐⭐⭐ |
| [knowledge-base-requirements.md](knowledge-base/knowledge-base-requirements.md) | **知识库 & 用户数据需求** — 2.0 规范 | 内部标准 | ⭐⭐⭐ |
| [voice_client_integration.md](api-design/voice_client_integration.md) | **PC 客户端语音接入指南** — 三场景(按钮/唤醒词/桌宠)完整契约 | 客户端 | ⭐⭐⭐ |
| [desktop_pet_voice.md](api-design/desktop_pet_voice.md) | **桌宠对话页语音接入** — 麦克风按钮极简版 | 何建峰 #42 | ⭐⭐⭐ |

**适合人群:** 后端开发、系统设计师、API 设计者

---

## 📖 开发规范

| 文件 | 说明 | 适用范围 | 优先级 |
|------|------|---------|--------|
| [skill-development-guide.md](development-guides/skill-development-guide.md) | **Skill 开发标准流程** — 模板 + operationId 总表 | Skill 开发 | ⭐⭐⭐ |
| [adapter-development-guide.md](development-guides/adapter-development-guide.md) | **Mock → Adapter 对接指南** — 实现真实 API 对接 | 适配器开发 | ⭐⭐⭐ |
| [intent-enhancement-guide.md](development-guides/intent-enhancement-guide.md) | **意图分类增强方案** — Code 节点 + ConvVar | NLU 优化 | ⭐⭐⭐ |
| [github-collaboration-guide.md](development-guides/github-collaboration-guide.md) | **GitHub 团队协同指南** — 分支策略 + PR 流程 | 团队协作 | ⭐⭐ |

**适合人群:** 开发工程师、Skill 开发者、系统集成师

---

## 🧠 知识库建设

| 文件 | 说明 | 应用场景 | 优先级 |
|------|------|---------|--------|
| [kb-template-coupon.md](knowledge-base/kb-template-coupon.md) | **业务模板：团购核销** — 痛点 + 方案 + FAQ | 知识库示例 | ⭐⭐⭐ |
| [kb-template-recharge.md](knowledge-base/kb-template-recharge.md) | **业务模板：充值与包时** — 痛点 + 方案 + FAQ | 知识库示例 | ⭐⭐⭐ |

**适合人群:** 产品、运营、知识库管理员

---

## 🧪 测试与验证

### 测试报告（主)

| 文件 | 版本 | 用例数 | 通过率 | 更新日期 | 优先级 |
|------|------|--------|--------|---------|--------|
| [test-report-100.md](testing/test-report-100.md) | v7.0 | 100 条 | ✅ | 2026-04-02 | ⭐⭐⭐ |
| [test-report-100-review.md](testing/test-report-100-review.md) | 深度审查 | 100 条 | 质量分析 | 2026-04-02 | ⭐⭐ |
| [test-failed-retest.md](testing/test-failed-retest.md) | 失败用例 | — | 重测总结 | 2026-04-01 | ⭐⭐ |

### 测试结果存档（exploration-results/ 目录）

| 文件 | 说明 | 版本 | 状态 |
|------|------|------|------|
| [exploration-results/v9-test-report.md](exploration-results/v9-test-report.md) | v9 测试报告 | v9 LangGraph | 参考 |
| [exploration-results/v8-test-report.md](exploration-results/v8-test-report.md) | v8 测试报告 | v8 LangGraph | 参考 |
| [exploration-results/v7-test-report.md](exploration-results/v7-test-report.md) | **v7 核心证明** | v7 | ✅ 63 条，95.2% 通过 |
| [exploration-results/v6-enhanced-test.md](exploration-results/v6-enhanced-test.md) | v6 测试报告 | v6 稳定版 | ✅ 34 条，100% 通过 |
| [exploration-results/deepseek-model-test.md](exploration-results/deepseek-model-test.md) | DeepSeek 模型测试 | v5 | ✅ 57 条，98.2% 通过 |
| [exploration-results/multiturn-context.md](exploration-results/multiturn-context.md) | 多轮对话上下文探索 | 技术验证 | 参考 |
| [exploration-results/dify-langgraph-integration.md](exploration-results/dify-langgraph-integration.md) | Dify + LangGraph 集成探索 | 技术验证 | 参考 |

**适合人群:** QA、测试工程师、性能优化师

---

## 📋 项目管理与协同

| 文件 | 说明 | 周期 | 优先级 |
|------|------|------|--------|
| [mvp-task-plan.md](project-management/mvp-task-plan.md) | **W1-W3 任务清单** — MVP 交付计划 | W1-W3 | ⭐⭐⭐ |
| [w0-checkpoint-report.md](project-management/w0-checkpoint-report.md) | **W0 检查点汇报** — 完成情况统计 | W0 | ⭐⭐⭐ |
| [8claw_实施计划_v9.md](project-management/8claw_实施计划_v9.md) | **v9 实施计划** — 阶段五含语音代理决策 | W3+ | ⭐⭐⭐ |

**适合人群:** 项目经理、技术负责人、团队协同者

---

## 🗂️ 归档文档（archive/ 目录）

| 文件 | 被覆盖于 | 说明 |
|------|---------|------|
| [archive/8claw-dev-plan.md](archive/8claw-dev-plan.md) | → [project-management/mvp-task-plan.md](project-management/mvp-task-plan.md) | 早期版本，已弃用 |
| [archive/8claw-v4-tech-report.md](archive/8claw-v4-tech-report.md) | → [v6/v7 测试报告](exploration-results/) | v4 技术验证，已过时 |
| [archive/agent-dev-exploration.md](archive/agent-dev-exploration.md) | → [各版本测试报告](exploration-results/) | Agent 开发探索，已过时 |
| [archive/product-leader-playbook.md](archive/product-leader-playbook.md) | → [project-management/mvp-task-plan.md](project-management/mvp-task-plan.md) | 早期产品方案，已弃用 |

**说明:** 这些文件因为内容已被最新文档覆盖，仅保留以供历史参考

---

## 📊 文档统计

```
总计: 39 个文档
├─ 核心文档：2
├─ 产品设计：4
├─ 技术架构：5
├─ 部署运维：3
├─ API 设计：3
├─ 开发规范：4
├─ 知识库：2
├─ 测试报告：3 + 7 个探索结果
├─ 项目管理：2
└─ 归档：4
```

---

## 🎓 按角色推荐阅读

### 👨‍💼 产品经理
1. [product-design/product-ai-design.md](product-design/product-ai-design.md) — 产品全景
2. [product-design/user-system-design.md](product-design/user-system-design.md) — 数据模型
3. [knowledge-base/kb-template-coupon.md](knowledge-base/kb-template-coupon.md) & [knowledge-base/kb-template-recharge.md](knowledge-base/kb-template-recharge.md) — 知识库示例

### 🏗️ 系统架构师
1. [architecture/architecture-roadmap.md](architecture/architecture-roadmap.md) — 整体规划
2. [product-design/user-system-design.md](product-design/user-system-design.md) — 数据库设计
3. [architecture/langgraph-optimization.md](architecture/langgraph-optimization.md) — 性能优化

### 👨‍💻 后端开发
1. [deployment/mvp-deployment-guide.md](deployment/mvp-deployment-guide.md) — 快速启动
2. [development-guides/skill-development-guide.md](development-guides/skill-development-guide.md) — Skill 开发
3. [development-guides/adapter-development-guide.md](development-guides/adapter-development-guide.md) — API 对接
4. [knowledge-base/knowledge-base-requirements.md](knowledge-base/knowledge-base-requirements.md) — 数据规范

### 🔧 DevOps/运维
1. [deployment/mvp-deployment-guide.md](deployment/mvp-deployment-guide.md) — 当前方案
2. [deployment/server-deployment-guide.md](deployment/server-deployment-guide.md) — 详细配置
3. [deployment/cloud-deployment-guide.md](deployment/cloud-deployment-guide.md) — 云端方案

### 🧪 QA/测试
1. [testing/test-report-100.md](testing/test-report-100.md) — 最新报告
2. [exploration-results/v7-test-report.md](exploration-results/v7-test-report.md) — 详细分析
3. [testing/test-report-100-review.md](testing/test-report-100-review.md) — 质量深度审查

### 📊 项目经理
1. [project-management/mvp-task-plan.md](project-management/mvp-task-plan.md) — 任务计划
2. [project-management/w0-checkpoint-report.md](project-management/w0-checkpoint-report.md) — 进度报告
3. [product-design/progress-report-20260401.md](product-design/progress-report-20260401.md) — 最新进展

---

## 🔍 文档查询技巧

### 按主题快速找文件

| 文件 | 说明 |
|------|------|
| [api-design/billing-api-requirements.md](api-design/billing-api-requirements.md) | 计费系统 API 需求 |
| [adapter-development-guide.md](development-guides/adapter-development-guide.md), [development-guides/adapter-development-guide.md](development-guides/adapter-development-guide.md) | Mock → API 对接 |
| [development-guides/skill-development-guide.md](development-guides/skill-development-guide.md) | Skill 开发指南 |
| [knowledge-base-requirements.md](knowledge-base/knowledge-base-requirements.md), [knowledge-base/knowledge-base-requirements.md](knowledge-base/knowledge-base-requirements.md) | 数据规范 |

---

## ✅ 使用建议

1. **首次新手：** 从 [README.md](README.md) 开始，了解版本进度
2. **快速启动：** 直接跳到 [mvp-deployment-guide.md](mvp-deployment-guide.md)
3. **深度学习：** 按照"按角色推荐"找到对应文档，依次阅读
4. **问题排查：** 利用"文档查询技巧"快速定位相关文档
5. **查看历史：** 对比 [CHANGELOG.md](CHANGELOG.md) 了解版本演进

---

**需要帮助？** 查看本文档导航栏或角色推荐，快速找到你需要的文档！
