# docs 目录结构说明

本目录包含 8PClaw 项目的完整文档系统，共 39 个 Markdown 文件，组织如下：

## 📁 目录结构

```
docs/
├── README.md                           # 【入口】官方索引
├── DOCS_CATALOG.md                    # 【推荐】完整分类目录 + 角色推荐
├── _DIRECTORY_MAP.md                  # 【本文】目录结构说明
│
├── 【核心对照】
├── CHANGELOG.md                        # 版本演进记录
│
├── 【产品与业务】
├── product-ai-design.md               # AI 产品设计方案
├── product-ai-workplan.md             # 产品工作实施计划
├── user-system-design.md              # 用户系统数据设计
├── kb-template-coupon.md              # 业务模板：团购核销
├── kb-template-recharge.md            # 业务模板：充值与包时
│
├── 【技术架构】
├── architecture-roadmap.md            # 架构演进路线图
├── langgraph-optimization.md          # LangGraph 优化方案
├── optimization-analysis.md           # 性能深度分析
├── framework-comparison.md            # Python 框架对比
├── framework-comparison-go.md         # Go 框架对比
│
├── 【API & 系统设计】
├── billing-api-requirements.md        # 计费系统 API 需求
├── external-requirements.md           # 外部信息需求清单
├── knowledge-base-requirements.md     # 知识库数据规范
│
├── 【开发指南】
├── skill-development-guide.md         # Skill 开发标准流程
├── adapter-development-guide.md       # Mock → API 对接指南
├── intent-enhancement-guide.md        # 意图分类增强方案
├── github-collaboration-guide.md      # GitHub 协同指南
│
├── 【部署运维】
├── mvp-deployment-guide.md            # 【推荐】v7 部署指南（11步）
├── server-deployment-guide.md         # 本地服务器部署
├── cloud-deployment-guide.md          # 云端部署方案
│
├── 【测试报告】
├── test-report-100.md                 # 【最新】100 条测试用例报告
├── test-report-100-review.md          # 深度质量审查
├── test-failed-retest.md              # 失败用例重测
│
├── 【项目管理】
├── mvp-task-plan.md                   # W1-W3 任务清单
├── w0-checkpoint-report.md            # W0 进度报告
├── progress-report-20260401.md        # 项目进度汇报
│
├── exploration-results/               # 【存档区】版本迭代测试结果
│   ├── v9-test-report.md             # v9 LangGraph 测试
│   ├── v8-test-report.md             # v8 LangGraph 测试
│   ├── v7-test-report.md             # v7 核心证明（95.2% 通过）
│   ├── v6-enhanced-test.md           # v6 稳定版（100% 通过）
│   ├── deepseek-model-test.md        # DeepSeek 模型验证
│   ├── multiturn-context.md          # 多轮对话上下文
│   └── dify-langgraph-integration.md # 框架集成探索
│
└── archive/                           # 【归档区】已弃用文档
    ├── 8claw-dev-plan.md             # → 使用 mvp-task-plan.md
    ├── 8claw-v4-tech-report.md       # → 查看 exploration-results/
    ├── agent-dev-exploration.md      # → 查看 exploration-results/
    └── product-leader-playbook.md    # → 使用 mvp-task-plan.md
```

## 🎯 快速查找

### 按用途查找

| 我想... | 查看这些文件 |
|---------|------------|
| 快速部署项目 | `mvp-deployment-guide.md` |
| 了解产品功能 | `product-ai-design.md` |
| 对接外部 API | `billing-api-requirements.md`, `adapter-development-guide.md` |
| 开发 Skill | `skill-development-guide.md` |
| 查看测试结果 | `test-report-100.md`, `exploration-results/v7-test-report.md` |
| 了解数据模型 | `user-system-design.md`, `knowledge-base-requirements.md` |
| 优化性能 | `langgraph-optimization.md`, `optimization-analysis.md` |
| 搭建知识库 | `knowledge-base-requirements.md`, `kb-template-*.md` |

### 按角色查找

| 我的角色 | 推荐文档 | 优先级 |
|---------|---------|--------|
| 产品经理 | `product-ai-design.md`, `user-system-design.md` | ⭐⭐⭐ |
| 架构师 | `architecture-roadmap.md`, `langgraph-optimization.md` | ⭐⭐⭐ |
| 后端开发 | `skill-development-guide.md`, `knowledge-base-requirements.md` | ⭐⭐⭐ |
| DevOps | `mvp-deployment-guide.md`, `server-deployment-guide.md` | ⭐⭐⭐ |
| QA/测试 | `test-report-100.md`, `exploration-results/v7-test-report.md` | ⭐⭐⭐ |
| 项目经理 | `mvp-task-plan.md`, `progress-report-20260401.md` | ⭐⭐⭐ |

## 📊 文件分类统计

```
总计：39 个活跃文档 + 4 个归档文档

按类别：
├─ 核心文档（2）：README, CHANGELOG
├─ 产品设计（5）：设计、规划、模板、用户系统
├─ 技术架构（5）：架构、框架、优化
├─ 部署运维（3）：官方、本地、云端
├─ API 系统（3）：计费、外部、知识库
├─ 开发规范（4）：Skill、Adapter、意图、协同
├─ 测试报告（10）：主报告 + 探索结果  
└─ 项目管理（3）：任务、进度、检查点
```

## 🔍 按版本查找

| 版本 | 关键文件 | 状态 |
|------|---------|------|
| **v7（当前）** | `README.md` v7 章节, `exploration-results/v7-test-report.md` | ✅ 95.2% 通过 |
| **v6（稳定）** | `exploration-results/v6-enhanced-test.md` | ✅ 100% 通过 |
| **v5** | `exploration-results/deepseek-model-test.md` | ✅ 98.2% 通过 |
| **v1-v4** | `archive/` 目录 | 📦 归档 |

## 💡 使用建议

1. **首次读者** → 从 `DOCS_CATALOG.md` 的"按角色推荐"开始
2. **快速启动** → 直接打开 `mvp-deployment-guide.md`
3. **深度学习** → 选择你的角色，按推荐顺序阅读
4. **快速查询** → 使用本文的"快速查找"表格
5. **历史追踪** → 查看 `CHANGELOG.md` 了解版本演进

## 📝 文件更新日期

最新更新文件（按修改时间）：

```
2026-04-02  test-report-100.md, test-report-100-review.md
2026-04-02  product-ai-workplan.md, product-ai-design.md  
2026-04-02  progress-report-20260401.md, optimization-analysis.md
2026-04-02  user-system-design.md
2026-04-01  test-failed-retest.md
2026-03-31  CHANGELOG.md
2026-03-30  architecture-roadmap.md, mvp-deployment-guide.md (及其他 15 个)
```

## 🚀 开始使用

**→ 推荐从 [`DOCS_CATALOG.md`](DOCS_CATALOG.md) 开始浏览！**

或者如果你知道你要找什么：

- 🏃 快速部署：[mvp-deployment-guide.md](mvp-deployment-guide.md)
- 🔗 API 对接：[billing-api-requirements.md](billing-api-requirements.md)
- 👨‍💻 开始开发：[skill-development-guide.md](skill-development-guide.md)
- 📊 查看测试：[test-report-100.md](test-report-100.md)
- 📈 项目进度：[progress-report-20260401.md](progress-report-20260401.md)

---

**最后更新：2026-04-02**
