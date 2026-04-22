# 开发指南完整导航

> **版本**：2.0 | **最后更新**：2026-04-02  
> **用途**：为开发者提供完整的技能学习路径和参考指南

---

## 🚀 快速开始（选择你的开发角色）

### 👨‍💻 初次开发者
1. **阅读** → [项目架构概览](../architecture/architecture-roadmap.md) （15 分钟）
2. **运行** → [部署指南](../deployment/mvp-deployment-guide.md) （30 分钟）
3. **开发** → [Skill 开发指南](skill-development-guide.md) (完整流程)
4. **集成** → [API 对接指南](adapter-development-guide.md) （真实接口）

### 🔧 后端系统开发者
1. **系统设计** → [用户系统架构](../product-design/user-system-design.md)
2. **框架选择** → [编排框架对比](../architecture/framework-comparison.md)
3. **开发实施** → [Skill 开发规范](skill-development-guide.md)
4. **性能优化** → [LangGraph 优化指南](../architecture/langgraph-optimization.md)

### 🤖 NLU/AI 开发者
1. **意图获取** → [意图分类增强](intent-enhancement-guide.md)
2. **验证方法** → [性能深度分析](../architecture/optimization-analysis.md)
3. **框架理解** → [框架选型对比](../architecture/framework-comparison.md)

### 🌐 API 集成开发者
1. **API 文档** → [计费系统 API](../api-design/billing-api-requirements.md)
2. **适配方法** → [Adapter 开发指南](adapter-development-guide.md)
3. **测试验证** → [测试报告](../testing/test-report-100.md)

### 👥 团队协同开发者
1. **开发流程** → [GitHub 协同指南](github-collaboration-guide.md)
2. **代码规范** → [Skill 开发规范](skill-development-guide.md)
3. **团队协作** → [团队进度跟踪](../project-management/mvp-task-plan.md)

---

## 📚 完整开发指南目录

### 核心开发指南

| 文档 | 说明 | 适合 | 优先级 | 工作量 |
|------|------|------|--------|--------|
| [skill-development-guide.md](skill-development-guide.md) | **Skill 开发标准流程** - 完整的开发生命周期 | 所有开发者 | ⭐⭐⭐ | 2h |
| [adapter-development-guide.md](adapter-development-guide.md) | **Adapter 对接指南** - Mock → 真实 API 转换 | 后端/系统开发 | ⭐⭐⭐ | 2h |
| [intent-enhancement-guide.md](intent-enhancement-guide.md) | **意图分类增强** - NLU 优化技巧 | NLU/AI 开发 | ⭐⭐⭐ | 1.5h |
| [github-collaboration-guide.md](github-collaboration-guide.md) | **GitHub 协同指南** - 分支、PR、代码审查 | 所有开发者 | ⭐⭐ | 1h |

### 配套技术文档

| 文档 | 说明 | 关联核心指南 |
|------|------|-------------|
| [../architecture/langgraph-optimization.md](../architecture/langgraph-optimization.md) | LangGraph 框架优化 | Skill 开发 |
| [../architecture/framework-comparison.md](../architecture/framework-comparison.md) | Python 编排框架对比 | 系统设计 |
| [../architecture/optimization-analysis.md](../architecture/optimization-analysis.md) | 性能深度分析 | 意图分类 |
| [../api-design/billing-api-requirements.md](../api-design/billing-api-requirements.md) | 计费 API 需求 | Adapter 对接 |
| [../api-design/external-requirements.md](../api-design/external-requirements.md) | 外部系统需求 | Adapter 对接 |

### 参考资源

| 资源 | 用途 |
|------|------|
| [../knowledge-base/knowledge-base-requirements.md](../knowledge-base/knowledge-base-requirements.md) | 数据交互规范 |
| [../knowledge-base/BUSINESS_SCENARIO_TEMPLATE.md](../knowledge-base/BUSINESS_SCENARIO_TEMPLATE.md) | 业务场景模板 |
| [../testing/test-report-100.md](../testing/test-report-100.md) | 测试用例参考 |
| [../deployment/mvp-deployment-guide.md](../deployment/mvp-deployment-guide.md) | 本地测试部署 |

---

## 🎯 学习路径（按深度）

### 入门路径（1 天）

```
Day 1:
  05min → 项目架构概览
  25min → 部署到本地
  30min → 浏览 Skill 开发指南（章节 1-3）
  ——
  总计：1h左右
```

### 基础开发（3-5 天）

```
Day 1: 架构与环境
  - 读 architecture-roadmap.md (15 min)
  - 按 mvp-deployment-guide.md 部署 (30 min)
  
Day 2-3: Skill 开发
  - Skill 开发指南 完整精读 (2-3h)
  - 实践：自己写一个简单 Skill
  
Day 4-5: 集成与测试
  - Intent 增强指南 (1h)
  - 看 test-report-100.md 了解测试方法 (30 min)
  - 实践：测试自己写的 Skill
```

### 高级开发（1-2 周）

```
Week 1:
  - Adapter 对接指南 精读 (2h)
  - 实践：选一个真实 API 写 Adapter
  - Framework 对比分析 (1h)
  
Week 2:
  - 性能优化分析 (1.5h)
  - 代码审查 + GitHub flow (1h)
  - 参与项目 PR、Code Review
```

---

## 💡 题目导向的学习（按解决的问题）

### 我想...

| 需求 | 相关文档 |
|------|---------|
| **写一个 Skill** | [skill-development-guide.md](skill-development-guide.md) - 章节 1-4 |
| **对接外部 API** | [adapter-development-guide.md](adapter-development-guide.md) → [../api-design/billing-api-requirements.md](../api-design/billing-api-requirements.md) |
| **优化意图识别** | [intent-enhancement-guide.md](intent-enhancement-guide.md) → [../architecture/optimization-analysis.md](../architecture/optimization-analysis.md) |
| **提升性能** | [../architecture/langgraph-optimization.md](../architecture/langgraph-optimization.md) → [performance-tuning](../architecture/optimization-analysis.md) |
| **理解数据格式** | [../knowledge-base/knowledge-base-requirements.md](../knowledge-base/knowledge-base-requirements.md) |
| **团队协同开发** | [github-collaboration-guide.md](github-collaboration-guide.md) |
| **学习框架选型** | [../architecture/framework-comparison.md](../architecture/framework-comparison.md) |
| **看测试用例** | [../testing/test-report-100.md](../testing/test-report-100.md) |

---

## 📋 Skill 开发检查清单

使用 [skill-development-guide.md](skill-development-guide.md) 时的快速参考：

- [ ] **§1 - 快速入门**
  - [ ] 复制 Skill 基础代码
  - [ ] 理解 3 个核心字段（operationId, description, parameters）
  
- [ ] **§2 - 详细设计**
  - [ ] 定义输入输出字段
  - [ ] 设计错误处理
  - [ ] 准备测试用例
  
- [ ] **§3 - 实现**
  - [ ] 在 Dify 中创建 Skill
  - [ ] 配置参数和字段
  - [ ] 实现核心逻辑
  
- [ ] **§4 - 测试**
  - [ ] 单元测试通过
  - [ ] 集成测试通过
  - [ ] 参照 [../testing/test-report-100.md](../testing/test-report-100.md) 的测试用例
  
- [ ] **§5 - 优化**
  - [ ] 性能评测
  - [ ] 错误处理完善
  - [ ] 文档更新

---

## 🔗 最新技术栈

| 技术 | 版本 | 学习资源 |
|------|------|---------|
| **LangGraph** | 最新 | [langgraph-optimization.md](../architecture/langgraph-optimization.md) |
| **Dify** | v7.0 | [mvp-deployment-guide.md](../deployment/mvp-deployment-guide.md) |
| **PostgreSQL** | 13+ | [user-system-design.md](../product-design/user-system-design.md) |
| **Python** | 3.10+ | [framework-comparison.md](../architecture/framework-comparison.md) |

---

## ❓ 常见问题

| 问题 | 答案 |
|------|------|
| **从哪里开始？** | 根据你的角色选择上面的"快速开始"部分 |
| **Skill vs Adapter 的区别？** | → [skill-development-guide.md](skill-development-guide.md) §1.1 和 [adapter-development-guide.md](adapter-development-guide.md) 的比较表 |
| **我写好的 Skill 如何集成到项目？** | → [github-collaboration-guide.md](github-collaboration-guide.md) PR 流程 |
| **如何验证我的代码性能？** | → [../architecture/optimization-analysis.md](../architecture/optimization-analysis.md) + [../testing/test-report-100.md](../testing/test-report-100.md) |
| **想优化意图识别准确率？** | → [intent-enhancement-guide.md](intent-enhancement-guide.md) |
| **需要更新知识库格式？** | → [../knowledge-base/knowledge-base-requirements.md](../knowledge-base/knowledge-base-requirements.md) |

---

## 📊 文档关联图

```
Skill 开发指南 ←→ GitHub 协同指南
    ↓              ↓
意图分类增强 ← → 性能优化分析
    ↓              ↓
框架对比 ← → LangGraph 优化
              ↓
    Adapter 对接指南
         ↓
    API 需求文档
```

---

## 🆘 获取帮助

- **快速问题**：查看本文档的"常见问题"部分或对应指南的 FAQ
- **开发卡住**：查看 [../testing/test-report-100.md](../testing/test-report-100.md) 中的类似场景
- **性能问题**：参考 [../architecture/optimization-analysis.md](../architecture/optimization-analysis.md)
- **代码审查**：遵循 [github-collaboration-guide.md](github-collaboration-guide.md) 的 PR 标准
- **架构决策**：咨询 [../architecture/architecture-roadmap.md](../architecture/architecture-roadmap.md)

---

**最后更新**：2026-04-02  
**下一步推荐**：选择你的开发角色，按照对应的"快速开始"路径开始学习！
