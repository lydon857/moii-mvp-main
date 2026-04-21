# ⚠️ DEPRECATED — 该目录已废弃

**状态**：不沿用，不要继续提交代码、不要部署。
**标记时间**：2026-04-21

## 为什么废弃

8P 店长 Agent 的目标形态是 **langgraph-server 内部共架构 app**：
- 新位置：`langgraph-server/apps/bot8p/`
- 容器：`langgraph-bot8p`（同镜像、APP=bot8p、端口 8200）
- 设计文档：`docs/architecture/platform_management_design.md` §四

本目录（agent-shopkeeper）是早期独立仓版本，保留作为工具/prompt 参考，但不再演进。

## 替代路径

| 能力 | 原位置（本目录） | 新位置 |
|---|---|---|
| Agent 入口 | `main.py` FastAPI :8005 | `langgraph-server/apps/bot8p/main.py` :8200 |
| Tool calling | `agent.py` Ollama tool loop | `engine/executor.py` + `apps/bot8p/tools/` |
| 6 个 tool | `tools.py` mock 聚合 | 将重写为 adapter（8圈 / 无盘 / 收银） |
| Prompt | `prompts.py` | `apps/bot8p/prompts/` |

## 店长端新范围（2026-04-21 定调）

**只做一件事**：智能 Agent。
- 功能 A：帮店长**修改店铺相关设置**（价格、营业时段、会员政策等，走二次确认）
- 功能 B：**查询报表 / 营收情况**（今日/昨日/本周 + 交班报告 + 设备/库存）
- **不做** CRUD 后台管理页面

## 交接提醒

- `qq-adapter/dify_client.py` 的 `_chat_agent` 模式仍指向本目录 :8005，一并视为 deprecated。
- 实际 Phase 3 启动时，移除 qq-adapter 的 agent 分支 + 删除本目录。
