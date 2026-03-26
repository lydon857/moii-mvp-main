# 8PClaw — 网吧智能助手

> Dify + DeepSeek + LobeChat 的网吧 AI 助手 MVP

## 架构

```
LobeChat(:3210) → dify2openai(:3000) → Dify Chatflow → Mock API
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
# Dify 控制台: http://localhost:80
# LobeChat:    http://localhost:3210
# Adapter:     http://localhost:3000
```

## 项目结构

```
8claw/
├── chatflow-dsl/            # Dify Chatflow DSL（v1-v5 + DeepSeek）
├── dify2openai/             # 协议转换（Dify API → OpenAI 格式）
├── mock-api-billing/        # 计费系统 Mock(:8001)
├── mock-api-maintenance/    # 无盘系统 Mock(:8002)
├── mock-api-menu/           # 菜单系统 Mock(:8003)
├── knowledge-base/          # 知识库文件（游戏 + FAQ）
├── webapp-conversation/     # Dify 官方聊天 WebApp（定制版）
├── docs/                    # 文档（见 docs/README.md）
├── test-v4.py               # 单轮自动化测试（16 条）
├── test-multiturn.py         # 多轮对话测试（20 轮）
└── docker-compose.yaml      # 全部服务编排
```

## 服务端口

| 端口 | 服务 |
|------|------|
| 80 | Dify（控制台 + API） |
| 3000 | dify2openai adapter |
| 3210 | LobeChat |
| 8001 | Mock API — 计费 |
| 8002 | Mock API — 运维 |
| 8003 | Mock API — 菜单 |

## 文档

详见 **[docs/README.md](docs/README.md)** — 完整文档索引。

## 当前进度

- [x] W0：技术验证通过（Dify + DeepSeek + 5 Skill + LobeChat）
- [ ] W1：计费 Skill 对接真实 8 圈 API
- [ ] W2：全部 Skill 上线 + QQ 机器人
- [ ] W3：测试 + 部署包 + 首批网吧上线
