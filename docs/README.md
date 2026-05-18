# MOII 项目文档索引

> 最后更新: 2026-05-15
> MOII（原名 8claw）项目开发所需的全部文档。
> 根项目 README 见 [../README.md](../README.md)。

---

## 一、战略方案 — `plans/`

| 路径 | 内容 |
|---|---|
| [plans/current/](plans/current/) | 5/10-5/15 最新版战略方案：项目现状分析 / MOII / bot8p 平台化方案 / AI 底座评估 / 硬件采购规格 / 店长端 Agent 清单 |
| [plans/archive/](plans/archive/) | 4 月旧版归档：MOII_方案_V2.0 (3/21) / V3.3 (4/10) / Agent化转向方案 / 8圈对接需求 |

**最新项目当前状态** → [plans/current/项目现状分析_v1.0_2026-05-12.md](plans/current/项目现状分析_v1.0_2026-05-12.md)

---

## 二、工作计划 — `workplans/`

| 路径 | 内容 |
|---|---|
| [workplans/long-term/](workplans/long-term/) | 长期规划：8claw 实施计划 v9 / MOII 版本计划 / 8P 店长端长期规划 |
| [workplans/long-term/legacy/](workplans/long-term/legacy/) | 历史版本（v0.4-v1.0 实施计划） |
| [workplans/2026-04/](workplans/2026-04/) | 4 月任务：W2/W3/W4 邓晖任务规划 + mvp-task-plan |
| [workplans/2026-05/](workplans/2026-05/) | 5 月任务（T1-T11 / B1-B13 执行清单，待填） |
| [workplans/references/](workplans/references/) | 参考资料：陈雪松交付清单等 |

---

## 三、日志 — `journal/`

| 路径 | 内容 |
|---|---|
| [journal/decisions/](journal/decisions/) | 决策纪要（AI 底座选型等） |
| [journal/checkpoint/](journal/checkpoint/) | 阶段 checkpoint（w0 报告等） |
| [journal/integrations/](journal/integrations/) | 集成日志（issue_50 Agent 整合等） |
| [journal/weekly-snapshots/](journal/weekly-snapshots/) | 每周项目快照（待填） |
| [journal/需求日志.md](journal/需求日志.md) | 需求变更日志 |

---

## 四、技术架构 — `architecture/`

按模块拆分：

| 路径 | 内容 |
|---|---|
| [architecture/memory/](architecture/memory/) | 记忆系统设计（phase2_memory_system_v2 等） |
| [architecture/voice/](architecture/voice/) | 语音架构（voice_proxy_design / room_and_guidance_protocol） |
| [architecture/privacy/](architecture/privacy/) | 隐私设计（health-data-privacy） |
| [architecture/platform/](architecture/platform/) | 平台管理设计 |
| [architecture/moii/](architecture/moii/) | MOII 实现架构（云端平台架构稿 / L4 Agent 动作流架构稿） |
| [architecture/rag/](architecture/rag/) | RAG 知识库设计与迁移（MIGRATION-LIGHTRAG / kb-templates / requirements 等） |
| [architecture/decisions/](architecture/decisions/) | Architecture Decision Records (ADR) |
| [architecture/archive/](architecture/archive/) | 老架构探索归档（framework-comparison / langgraph-optimization 等） |

---

## 五、API 设计 — `api/`

接口设计文档（langgraph-integration / desktop-pet voice/livekit / billing / voice client）。

---

## 六、运维 — `ops/`

| 路径 | 内容 |
|---|---|
| [ops/deployment/](ops/deployment/) | 部署指南（cloud / mvp / server / RTX3090 配置） |
| [ops/runbooks/](ops/runbooks/) | 运维 SOP（#428 灰度发布 / #429 chaos 演练，待补） |

---

## 七、测试 — `testing/`

测试报告与 e2e 验收计划（issue_50 / memory / v8 / v9 / test-report-100 等）。

---

## 八、各类 guide — `guides/`

| 路径 | 内容 |
|---|---|
| [guides/development/](guides/development/) | 开发指南（含 MOII 技术栈手册 / Skill 开发指南 / Adapter 开发 / Intent 增强 / GitHub 协作） |
| [guides/product-design/](guides/product-design/) | 产品设计（STT/TTS 决策 / 8quan 澄清 / 桌宠语音设计等） |
| [guides/onboarding/](guides/onboarding/) | 新人入门 |

---

## 九、历史归档 — `archive/`

| 路径 | 内容 |
|---|---|
| [archive/](archive/) | 早期方案 / 探索性技术报告 / Product Leader Playbook 等 |
| [archive/exploration/](archive/exploration/) | 技术探索结论（DeepSeek 测试 / Dify→LangGraph 迁移 / 多轮对话 / v6/v7 测试报告） |
| [archive/_backups-legacy/](archive/_backups-legacy/) | 旧 docs 自动备份 |

---

## 文档约定

- **新增决策** → `journal/decisions/` 以日期命名
- **每周项目快照** → `journal/weekly-snapshots/` 以周次命名
- **新增 ADR** → `architecture/decisions/NNNN-title.md`（按编号递增）
- **新增工作计划** → `workplans/YYYY-MM/` 按月组织
- **新增方案文档** → `plans/current/`，老版进 `plans/archive/`
- **历史项目里 4 月前的过时文档** → 已 archive，不动
