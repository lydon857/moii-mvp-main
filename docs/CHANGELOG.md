# MOII 文档变更日志

> 仅记录重大文档结构调整。功能/代码变更见 git history。

## 2026-05-15

- **文档大重组**：14 个一级目录合并为 9 个；中文目录全英文化（plans/workplans/journal/architecture/api/ops/testing/guides/archive）
- 顶层中文目录（方案文档/工作计划/日志文档）全部移到 docs/ 下
- KB 设计文档：`docs/knowledge-base/` → `docs/architecture/rag/`
- 根目录只留 1 个 README.md（其他 .md 移到 docs/plans/archive/ 或 docs/guides/development/）
- 老 DOCS_CATALOG.md 和 v4 CHANGELOG → `archive/legacy-catalogs/`
- 详见 PR #125
