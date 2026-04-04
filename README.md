# 墨一(Moii) — 电竞馆智能助手

> Dify + Ollama + Qwen2.5-7B 本地主用 + 云端 DeepSeek fallback 的电竞馆 AI 助手 MVP

## 架构

```
webapp-conversation(:3001) → Dify Chatflow → Mock API
                                │
                                ├── 计费 Agent → billing(:8001)
                                ├── 运维 Agent → maintenance(:8002)
                                ├── 点单 Agent → menu(:8003)
                                ├── 游戏推荐 → 知识库 RAG
                                └── FAQ → 知识库 RAG + billing(:8001)
```

## 快速启动

```bash
# 1. 启动全部服务
docker compose up -d

# 2. 访问
# Dify 控制台:          http://localhost:80
# webapp-conversation:  http://localhost:3001
```

## 项目结构

```
8claw/
├── chatflow-dsl/            # Dify Chatflow DSL（v1-v5 + Ollama Qwen2.5-7B）
├── dify2openai/             # 协议转换（已弃用，LobeChat 时代遗留，:3000）
├── mock-api-billing/        # 计费系统 Mock(:8001)
├── mock-api-maintenance/    # 无盘系统 Mock(:8002)
├── mock-api-menu/           # 菜单系统 Mock(:8003)
├── knowledge-base/          # 知识库文件（游戏 + FAQ）
├── webapp-conversation/     # C端聊天页面（基于 Dify webapp 定制，:3001）
│   └── 电竞黑金主题定制（配色/布局/字体 试验中）
├── docs/                    # 文档（见 docs/README.md）
├── test-v4.py               # 单轮自动化测试（16 条）
├── test-multiturn.py        # 多轮对话测试（20 轮）
└── docker-compose.yaml      # 全部服务编排（含 webapp-conversation:3001）
```

## 服务端口

| 端口 | 服务 | 说明 |
|------|------|------|
| 80 | Dify | 控制台 + Chat API |
| 3001 | webapp-conversation | C端聊天页面（Dify WebApp，电竞黑金主题） |
| 8001 | Mock API — 计费 | 余额/消费/套餐/session |
| 8002 | Mock API — 运维 | 机器状态/报障/重启 |
| 8003 | Mock API — 菜单 | 商品/热销/下单 |

## 文档

详见 **[docs/README.md](docs/README.md)** — 完整文档索引。

## 当前进度

- [x] W0：技术验证通过（Dify + Ollama Qwen2.5-7B + 5 Skill + Dify WebApp）
- [ ] W1：计费 Skill 对接真实 8 圈 API
- [ ] W2：全部 Skill 上线 + 机器人通信跑通 + 趣上网APP
- [ ] W3：测试 + 部署包 + 首批电竞馆上线
