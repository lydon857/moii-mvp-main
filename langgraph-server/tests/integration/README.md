# bot8p 集成测试

验证 bot8p 与真实外部依赖（PostgreSQL、Redis、上游 HTTP API）的交互。

## 依赖

集成测试需要 Docker 环境，由 `docker-compose.test.yml` 自动管理：

| 容器 | 镜像 | 用途 |
|------|------|------|
| test-postgres | pgvector/pgvector:pg16 | 真实 PostgreSQL，含自动建表 |
| test-redis | redis:7-alpine | 真实 Redis |
| test-runner | python:3.12-slim | pytest 执行环境 |

测试依赖已打包在 `requirements-dev.txt` 中：

```
pytest>=8.0.0
pytest-asyncio>=0.23.0
respx>=0.23.0
pytest-cov>=5.0.0
```

## 运行

### Docker 一键运行（推荐）

```bash
cd langgraph-server

# 构建并运行全部集成测试
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit

# 清理容器和数据卷
docker compose -f docker-compose.test.yml down -v
```

### 本地运行（需要本机 PostgreSQL + Redis）

```bash
cd langgraph-server

# 设置环境变量
export DB_HOST=localhost DB_PORT=5432 DB_USER=test DB_PASSWORD=test DB_NAME=moii_test
export REDIS_HOST=localhost REDIS_PORT=6379 REDIS_INTENT_DB=2
export PYTHONPATH=.

# 运行全部集成测试
pytest tests/integration/ -v --tb=short

# 运行单个场景
pytest tests/integration/test_db_integration.py -v
pytest tests/integration/test_auth_integration.py -v

# 带覆盖率
pytest tests/integration/ -v \
  --cov=apps.bot8p --cov=core.db_pool --cov=core.redis_client \
  --cov=engine.intent_cache --cov-report=term-missing
```

## 测试场景

| 文件 | 场景 | 用例数 |
|------|------|--------|
| test_db_integration.py | PostgreSQL 真实交互（建表、审计写入、CRUD、并发） | 7 |
| test_redis_integration.py | Redis 真实交互（intent_cache 双写、TTL、降级） | 5 |
| test_auth_integration.py | Auth 全链路（登录、缓存、401 重试、解密） | 5 |
| test_retry_integration.py | 重试/退避/超时 | 5 |
| test_audit_pipeline.py | 审计落库全链路（写入、PII 脱敏、跳过、容错） | 4 |
| test_fast_path_integration.py | fast_path 关键词快速路径 | 3 |
| test_cache_integration.py | 工具结果缓存一致性 | 2 |

## 环境变量

由 `docker-compose.test.yml` 自动注入，本地运行时需手动设置：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| DB_HOST | localhost | PostgreSQL 地址 |
| DB_PORT | 5432 | PostgreSQL 端口 |
| DB_USER | test | 数据库用户 |
| DB_PASSWORD | test | 数据库密码 |
| DB_NAME | moii_test | 数据库名 |
| REDIS_HOST | localhost | Redis 地址 |
| REDIS_PORT | 6379 | Redis 端口 |
| REDIS_INTENT_DB | 2 | Redis 意图缓存 DB 编号 |

## 注意事项

- 集成测试会操作真实数据库和 Redis，**不要在生产环境运行**
- 每个测试用例自动重置全局单例（连接池、Redis 客户端、auth token、intent_cache）
- 测试结束后自动清理 `bot8p_audit_log` 和 Redis intent_cache keys
- HTTP 上游调用通过 `respx` mock，不依赖真实上游服务
