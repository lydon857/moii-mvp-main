# 8PClaw 文档索引

> 最后更新: 2026-03-26

---

## 一、项目规划

| 文档 | 说明 | 状态 |
|------|------|------|
| [MVP 方案 V2.0](../Claw_MVP_方案_V2.0.md) | 总体方案：技术栈、团队、范围、4 周计划 | 基准文档 |
| [W1-W3 任务清单](mvp-task-plan.md) | 4 人 × 3 周任务分解、里程碑、风险 | **当前执行** |
| [外部需求清单](external-requirements.md) | 需要外部提供的信息（P0/P1/P2） | 待跟进 |

## 二、技术验证（W0 产出）

| 文档 | 说明 | 状态 |
|------|------|------|
| [W0 检查点汇报](w0-checkpoint-report.md) | W0 完成情况、问题修复、风险评估 | ✅ 已完成 |
| [DeepSeek 模型测试报告](exploration-results/deepseek-model-test.md) | 57 条测试，98.2% 通过率，含 API 日志验证 | ✅ 已完成 |
| [多轮对话探索报告](exploration-results/multiturn-context.md) | 多轮上下文保持、幻觉验证、summary 方案 | ✅ 已完成 |

## 三、开发规范

| 文档 | 说明 | 适用阶段 |
|------|------|---------|
| [Skill 开发规范](skill-development-guide.md) | Skill 标准流程 + 模板 + operationId 总表 | W1-W2 |
| [Mock → Adapter 对接指南](adapter-development-guide.md) | 代码模板、字段映射表、Checklist | W1-W2（API 文档到手后） |
| [意图分类增强方案](intent-enhancement-guide.md) | Code 节点 + Conversation Variable 操作指南 | W2 |

## 四、框架选型（参考）

| 文档 | 说明 |
|------|------|
| [编排框架对比 — Python](framework-comparison.md) | Dify / LangGraph / LlamaIndex / FastAPI / 混合方案 |
| [编排框架对比 — Go](framework-comparison-go.md) | Eino / LangChainGo / go-openai / 纯 Go |

> 决策结论：MVP 用 Dify，V2 切 LangGraph。骨架已搭建在 `8pclaw-langGraph/` 项目。

## 五、架构与部署

| 文档 | 说明 | 状态 |
|------|------|------|
| [架构演进路线图](architecture-roadmap.md) | 终态架构、MVP/V2/V3 分阶段演进、关键设计决策 | **架构基准** |
| [服务器部署方案](server-deployment-guide.md) | 本地部署：硬件要求、Docker Compose、网络配置 | 参考 |
| [云端部署方案](cloud-deployment-guide.md) | 全云方案：云服务器 + 云端模型（备选） | 参考 |

## 六、团队协作

| 文档 | 说明 |
|------|------|
| [GitHub 协同指南](github-collaboration-guide.md) | 分支策略、PR 流程、Issue 管理 |

---

## 已归档（历史文档）

以下文档内容已被更新的文档覆盖，保留作历史参考：

| 文档 | 被覆盖于 | 说明 |
|------|---------|------|
| ~~8claw-dev-plan.md~~ | [mvp-task-plan.md](mvp-task-plan.md) | 旧版开发计划，任务清单已更新 |
| ~~8claw-v4-tech-report.md~~ | [w0-checkpoint-report.md](w0-checkpoint-report.md) | v4 技术验证报告，已升级到 v5 |
| ~~agent-dev-exploration.md~~ | 多个文档 | 7 个探索课题，已完成的结论分散在各报告中 |
| ~~product-leader-playbook.md~~ | [mvp-task-plan.md](mvp-task-plan.md) | 产品执行手册，任务已细化到周计划 |
