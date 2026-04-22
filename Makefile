.PHONY: up down restart logs ps build rebuild health clean help

# 默认目标:显示帮助
.DEFAULT_GOAL := help

# 核心业务服务(不含 dify 官方服务,便于单独追日志)
CORE_SVCS := langgraph-server mock-api-billing mock-api-user mock-api-menu mock-api-memory mock-api-maintenance qq-adapter

help:  ## 显示所有可用命令
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

up:  ## 启动全栈
	docker compose up -d

down:  ## 停止全栈
	docker compose down

restart:  ## 重启全栈
	docker compose restart

ps:  ## 查看所有服务状态
	docker compose ps

logs:  ## 跟踪核心业务日志(不含 dify)
	docker compose logs -f --tail=100 $(CORE_SVCS)

logs-all:  ## 跟踪全部服务日志
	docker compose logs -f --tail=50

logs-lg:  ## 只看 langgraph-server
	docker compose logs -f --tail=200 langgraph-server

build:  ## 构建所有自定义镜像
	docker compose build

rebuild:  ## 强制无缓存重建 langgraph-server 并重启
	docker compose build --no-cache langgraph-server && docker compose up -d langgraph-server

health:  ## 健康检查:langgraph-server /health
	@curl -sf http://localhost:8100/health && echo "  ✓ langgraph-server OK" || echo "  ✗ langgraph-server DOWN"

clean:  ## 清理停止的容器和悬挂镜像(不动 volumes)
	docker compose down --remove-orphans
	docker image prune -f
