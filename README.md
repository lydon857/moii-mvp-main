# Claw MVP - 网吧智能助手

基于 Dify + Ollama + LobeChat 的网吧AI助手技术验证项目。

## 快速启动

### 1. 复制并配置环境变量
```bash
cp .env.example .env
# 编辑 .env，根据需要修改配置
```

### 2. 一键启动全部服务
```bash
docker compose up -d
```

### 3. 服务访问地址
| 服务 | 地址 | 说明 |
|------|------|------|
| Dify 控制台 | http://localhost:80 | 首次注册账号 |
| Dify API | http://localhost:80/api | Agent 调用入口 |
| Mock API | http://localhost:8000 | 8圈模拟接口 |
| Mock API 文档 | http://localhost:8000/docs | Swagger 文档 |

### 4. 启动 Ollama（本地模型）
```bash
# macOS
brew install ollama
ollama serve
ollama pull qwen2.5:7b

# Linux
curl -fsSL https://ollama.com/install.sh | sh
ollama serve
ollama pull qwen2.5:7b
```

### 5. Dify 配置 Ollama
1. 访问 http://localhost:80
2. 进入 设置 → 模型供应商 → Ollama
3. 填写：
   - Base URL: `http://host.docker.internal:11434`（macOS/Windows）或 `http://localhost:11434`（Linux）
   - 模型: `qwen2.5:7b`

## 项目结构

```
.
├── dify/                    # Dify 源码（git submodule 或克隆）
│   └── dsl/                 # Dify DSL 导入文件
│       ├── 8claw-agent.yml          # Agent 模式（单Agent+工具）
│       ├── 8claw-chatflow.yml       # Chatflow v1（意图分类+动态参数）
│       ├── 8claw-chatflowv2.yml     # Chatflow v2（+RAG知识库）
│       └── 8claw-chatflowv3.yml     # Chatflow v3（+多意图支持）
├── mock-api/                # 8圈 Mock API
│   ├── main.py             # FastAPI 代码
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── README.md
├── knowledge-base/          # RAG 知识库文档
│   ├── game/                # 游戏推荐知识库
│   └── faq/                 # 网吧FAQ知识库
├── docker-compose.yaml      # Dify + Mock API 统一编排
└── .env                     # 环境变量配置
```

## Mock API 接口

详见 [mock-api/README.md](mock-api/README.md)

| 分类 | 接口数 | 说明 |
|------|--------|------|
| 计费查询 | 3 | 余额、消费记录、套餐 |
| 无盘系统 | 3 | 机器状态、报障、重启 |
| 商品菜单 | 2 | 商品列表、热销 |

## 下一步

1. Dify 创建 Agent，配置 Custom Tool 调用 Mock API
2. 测试意图识别和路由
3. 接入 LobeChat 前端

## 技术验证清单

- [x] Dify 启动成功，账号可注册
- [x] Ollama 本地模型可调用
- [x] Dify 对接 Ollama 模型正常
- [x] Mock API 各接口可访问
- [x] Dify Chatflow 意图分类路由正常
- [x] Dify Chatflow + RAG 知识库检索正常
- [x] Dify Chatflow v3 多意图支持
- [ ] LobeChat 对接 Dify 成功
