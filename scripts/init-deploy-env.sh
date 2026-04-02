#!/bin/bash
# ── 8PClaw 场地部署初始化脚本 ──
# 为每个网吧场地生成唯一的强密码，写入 .env
# 用法: bash scripts/init-deploy-env.sh [site_name]

set -e

SITE_NAME="${1:-default}"
ENV_FILE=".env"

echo "🔧 8PClaw 场地部署初始化 — ${SITE_NAME}"
echo ""

# ── 生成随机密码 ──
gen_password() {
    openssl rand -base64 24 | tr -d '/+=' | head -c 24
}

gen_token() {
    openssl rand -hex 32
}

DB_PWD=$(gen_password)
REDIS_PWD=$(gen_password)
API_TOKEN=$(gen_token)
SECRET_KEY="sk-$(gen_token)"

# ── 检查 .env 是否存在 ──
if [ ! -f "$ENV_FILE" ]; then
    echo "❌ .env 文件不存在，请先从 .env.example 复制："
    echo "   cp .env.example .env"
    exit 1
fi

echo "📝 将更新以下密码（原值将被覆盖）："
echo "  DB_PASSWORD       → ${DB_PWD:0:6}..."
echo "  REDIS_PASSWORD    → ${REDIS_PWD:0:6}..."
echo "  LANGGRAPH_API_TOKEN → ${API_TOKEN:0:8}..."
echo "  SECRET_KEY        → ${SECRET_KEY:0:12}..."
echo ""

# ── 更新 .env 中的密码 ──
# DB_PASSWORD — 所有服务共用
if grep -q "^DB_PASSWORD=" "$ENV_FILE"; then
    sed -i.bak "s|^DB_PASSWORD=.*|DB_PASSWORD=${DB_PWD}|" "$ENV_FILE"
else
    echo "DB_PASSWORD=${DB_PWD}" >> "$ENV_FILE"
fi

# REDIS_PASSWORD
if grep -q "^REDIS_PASSWORD=" "$ENV_FILE"; then
    sed -i.bak "s|^REDIS_PASSWORD=.*|REDIS_PASSWORD=${REDIS_PWD}|" "$ENV_FILE"
else
    echo "REDIS_PASSWORD=${REDIS_PWD}" >> "$ENV_FILE"
fi

# CELERY_BROKER_URL — 内嵌 Redis 密码
CELERY_URL="redis://:${REDIS_PWD}@redis:6379/1"
if grep -q "^CELERY_BROKER_URL=" "$ENV_FILE"; then
    sed -i.bak "s|^CELERY_BROKER_URL=.*|CELERY_BROKER_URL=${CELERY_URL}|" "$ENV_FILE"
else
    echo "CELERY_BROKER_URL=${CELERY_URL}" >> "$ENV_FILE"
fi

# LANGGRAPH_API_TOKEN
if grep -q "^LANGGRAPH_API_TOKEN=" "$ENV_FILE"; then
    sed -i.bak "s|^LANGGRAPH_API_TOKEN=.*|LANGGRAPH_API_TOKEN=${API_TOKEN}|" "$ENV_FILE"
else
    echo "LANGGRAPH_API_TOKEN=${API_TOKEN}" >> "$ENV_FILE"
fi

# SECRET_KEY — Dify 签名密钥
if grep -q "^SECRET_KEY=" "$ENV_FILE"; then
    sed -i.bak "s|^SECRET_KEY=.*|SECRET_KEY=${SECRET_KEY}|" "$ENV_FILE"
else
    echo "SECRET_KEY=${SECRET_KEY}" >> "$ENV_FILE"
fi

# DEPLOY_ENV — 生产模式
if grep -q "^DEPLOY_ENV=" "$ENV_FILE"; then
    sed -i.bak "s|^DEPLOY_ENV=.*|DEPLOY_ENV=PRODUCTION|" "$ENV_FILE"
else
    echo "DEPLOY_ENV=PRODUCTION" >> "$ENV_FILE"
fi

# 向量数据库密码同步（都用 DB_PASSWORD）
for VAR in PGVECTOR_PASSWORD PGVECTO_RS_PASSWORD PGVECTOR_POSTGRES_PASSWORD; do
    if grep -q "^${VAR}=" "$ENV_FILE"; then
        sed -i.bak "s|^${VAR}=.*|${VAR}=${DB_PWD}|" "$ENV_FILE"
    else
        echo "${VAR}=${DB_PWD}" >> "$ENV_FILE"
    fi
done

# 清理 sed 备份文件
rm -f "${ENV_FILE}.bak"

echo "✅ 密码已更新！"
echo ""
echo "⚠️  后续还需手动操作："
echo "  1. 轮换 DeepSeek API Key: https://platform.deepseek.com"
echo "     更新 .env 中的 DEEPSEEK_API_KEY"
echo "  2. 更新 DIFY_DATASET_API_KEY（从 Dify 后台获取）"
echo "  3. 确认 FEE_API_HOST 指向正确的 8 圈计费服务地址"
echo ""
echo "🚀 完成后启动服务："
echo "  docker compose -f docker-compose.v8.yml up -d"
