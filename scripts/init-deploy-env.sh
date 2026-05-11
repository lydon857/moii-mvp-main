#!/bin/bash
# ── 墨一(MOOI) 场地部署初始化脚本 ──
# 为每个网吧场地生成唯一的强密码，写入 .env
# 用法:
#   bash scripts/init-deploy-env.sh [site_name]   # 生成 .env
#   bash scripts/init-deploy-env.sh --verify      # 仅做部署后环境检测

set -e

# ── 部署后环境检测模式 ──
if [ "${1:-}" = "--verify" ] || [ "${1:-}" = "verify" ]; then
    ENV_FILE=".env"
    COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yaml}"
    FAIL=0
    pass() { echo "  ✅ $1"; }
    fail() { echo "  ❌ $1"; FAIL=$((FAIL+1)); }
    warn() { echo "  ⚠️  $1"; }

    echo "🔍 墨一(MOOI) 部署后环境检测"
    echo ""

    # 1. 必需命令
    echo "[1/8] 检查依赖命令"
    for cmd in docker curl openssl; do
        command -v "$cmd" >/dev/null 2>&1 && pass "$cmd 已安装" || fail "$cmd 缺失"
    done
    docker compose version >/dev/null 2>&1 && pass "docker compose v2 可用" || fail "docker compose v2 不可用"
    echo ""

    # 2. .env 必填项
    echo "[2/8] 检查 .env 必填项"
    if [ ! -f "$ENV_FILE" ]; then
        fail ".env 不存在"
    else
        REQUIRED_VARS=(
            DB_PASSWORD REDIS_PASSWORD LANGGRAPH_API_TOKEN SECRET_KEY DEPLOY_ENV
            DEEPSEEK_API_KEY DIFY_DATASET_API_KEY FEE_API_HOST
        )
        for v in "${REQUIRED_VARS[@]}"; do
            val=$(grep -E "^${v}=" "$ENV_FILE" | head -1 | cut -d= -f2-)
            if [ -z "$val" ]; then
                fail "$v 未设置"
            elif echo "$val" | grep -qiE "your-|change-?me|todo|xxx|example"; then
                fail "$v 仍是占位值: ${val:0:20}..."
            else
                pass "$v 已设置"
            fi
        done

        # W4 H0/J1 (#94/#95) — LiveKit：仅当 ENABLED=true 才强校验凭证
        LK_ENABLED=$(grep -E "^LIVEKIT_ENABLED=" "$ENV_FILE" | head -1 | cut -d= -f2- | tr '[:upper:]' '[:lower:]')
        if [ "$LK_ENABLED" = "true" ]; then
            for v in LIVEKIT_API_KEY LIVEKIT_API_SECRET LIVEKIT_URL; do
                val=$(grep -E "^${v}=" "$ENV_FILE" | head -1 | cut -d= -f2-)
                if [ -z "$val" ]; then
                    fail "$v 未设置（LIVEKIT_ENABLED=true 必填）"
                else
                    pass "$v 已设置"
                fi
            done
        else
            warn "LIVEKIT_ENABLED=${LK_ENABLED:-false}（语音 Room 已禁用，桌宠走 HTTP /v1/audio/*）"
        fi
    fi
    echo ""

    # 3. compose 文件 + 容器状态
    echo "[3/8] 检查 Docker Compose 服务"
    if [ ! -f "$COMPOSE_FILE" ]; then
        fail "$COMPOSE_FILE 不存在"
    else
        UNHEALTHY=$(docker compose -f "$COMPOSE_FILE" ps --format '{{.Service}} {{.State}} {{.Status}}' 2>/dev/null | awk '$2!="running"{print $1}')
        if [ -z "$UNHEALTHY" ]; then
            pass "所有容器 running"
        else
            fail "未运行的服务: $(echo "$UNHEALTHY" | tr '\n' ' ')"
        fi
        # 列出 health=unhealthy
        UH=$(docker compose -f "$COMPOSE_FILE" ps --format '{{.Service}} {{.Status}}' 2>/dev/null | grep -i unhealthy || true)
        [ -z "$UH" ] && pass "无 unhealthy 容器" || fail "unhealthy: $UH"
    fi
    echo ""

    # 4. 端口监听
    echo "[4/8] 检查关键端口"
    for port in 5001 8100 80; do
        if (echo > /dev/tcp/127.0.0.1/$port) >/dev/null 2>&1; then
            pass "端口 $port 监听中"
        else
            warn "端口 $port 未监听(若该服务未启用可忽略)"
        fi
    done
    echo ""

    # 5. HTTP 健康探针
    echo "[5/8] 检查服务健康端点"
    LG_PORT="${LANGGRAPH_PORT:-8100}"
    if curl -fsS --max-time 5 "http://127.0.0.1:${LG_PORT}/health" >/dev/null 2>&1; then
        pass "langgraph-server /health OK"
    else
        fail "langgraph-server /health 不可达 (port=${LG_PORT})"
    fi
    if curl -fsS --max-time 5 "http://127.0.0.1/" >/dev/null 2>&1; then
        pass "Dify Web 入口可达"
    else
        warn "Dify Web 入口不可达(若未部署 Dify 可忽略)"
    fi
    echo ""

    # 6. 上游依赖连通性
    echo "[6/8] 检查上游依赖"
    FEE_HOST=$(grep -E "^FEE_API_HOST=" "$ENV_FILE" 2>/dev/null | cut -d= -f2- | tr -d '"' || true)
    if [ -n "$FEE_HOST" ]; then
        if curl -fsS --max-time 5 "${FEE_HOST}/health" >/dev/null 2>&1 \
           || curl -fsS --max-time 5 "${FEE_HOST}" >/dev/null 2>&1; then
            pass "8圈计费 API 可达: $FEE_HOST"
        else
            warn "8圈计费 API 不可达: $FEE_HOST"
        fi
    fi
    echo ""

    # 7. W4 数据库 schema（escalate_events / user_tickets）
    echo "[7/8] 检查 W4 表 schema"
    DB_PG_CONTAINER=$(docker compose -f "$COMPOSE_FILE" ps -q db_postgres 2>/dev/null | head -1)
    DB_USER=$(grep -E "^DB_USERNAME=" "$ENV_FILE" 2>/dev/null | cut -d= -f2- | tr -d '"' || echo postgres)
    DB_USER="${DB_USER:-postgres}"
    if [ -z "$DB_PG_CONTAINER" ]; then
        warn "db_postgres 容器未起，跳过 schema 检查"
    else
        for tbl in escalate_events user_tickets; do
            if docker exec -i "$DB_PG_CONTAINER" psql -U "$DB_USER" -d moii -tAc "SELECT 1 FROM information_schema.tables WHERE table_name='$tbl'" 2>/dev/null | grep -q 1; then
                pass "表 $tbl 已建"
            else
                fail "表 $tbl 缺失（首次部署应由 postgres-init/02 自动建；
                      已存在数据库可启动 langgraph 后由 _ensure_*_table 自动迁移）"
            fi
        done
        # W4 B1 user_sessions 扩 Room 字段
        for col in room_id participants guidance_state livekit_state room_updated_at; do
            if docker exec -i "$DB_PG_CONTAINER" psql -U "$DB_USER" -d moii -tAc "SELECT 1 FROM information_schema.columns WHERE table_name='user_sessions' AND column_name='$col'" 2>/dev/null | grep -q 1; then
                pass "user_sessions.$col 已扩"
            else
                fail "user_sessions.$col 缺失（W4 B1 #89 列；启 langgraph 自动迁移或手跑 02-create-moii-tables.sql）"
            fi
        done
    fi
    echo ""

    # 8. LiveKit 容器（仅 ENABLED=true 时严格检查）
    echo "[8/8] 检查 LiveKit（如启用）"
    # 防御：若 step 2 被改导致 LK_ENABLED 未赋值，这里兜底重读一次
    if [ -z "${LK_ENABLED:-}" ]; then
        LK_ENABLED=$(grep -E "^LIVEKIT_ENABLED=" "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2- | tr '[:upper:]' '[:lower:]')
    fi
    if [ "$LK_ENABLED" = "true" ]; then
        for svc in livekit livekit-agent; do
            CID=$(docker compose -f "$COMPOSE_FILE" --profile livekit ps -q "$svc" 2>/dev/null | head -1)
            if [ -n "$CID" ]; then
                STATE=$(docker inspect -f '{{.State.Status}}' "$CID" 2>/dev/null || echo unknown)
                if [ "$STATE" = "running" ]; then
                    pass "LiveKit 服务 $svc 运行中"
                else
                    fail "LiveKit 服务 $svc 状态: $STATE（docker compose --profile livekit up -d）"
                fi
            else
                fail "LiveKit 服务 $svc 未起（docker compose --profile livekit up -d）"
            fi
        done
    else
        pass "LiveKit 未启用 → 跳过容器检查"
    fi
    echo ""

    if [ "$FAIL" -eq 0 ]; then
        echo "🎉 检测通过，可以开始联调"
        exit 0
    else
        echo "❌ 检测失败：$FAIL 项需要处理"
        exit 1
    fi
fi

SITE_NAME="${1:-default}"
ENV_FILE=".env"

echo "🔧 墨一(MOOI) 场地部署初始化 — ${SITE_NAME}"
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
# W4 H0/J1 (#94/#95) — LiveKit 服务端凭证；ENABLED=false 时这俩没人用
LIVEKIT_KEY=$(openssl rand -base64 32 | tr -d '/+=' | head -c 32)
LIVEKIT_SECRET=$(openssl rand -base64 32 | tr -d '/+=' | head -c 32)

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
echo "  LIVEKIT_API_KEY   → ${LIVEKIT_KEY:0:8}...（仅 LIVEKIT_ENABLED=true 时生效）"
echo "  LIVEKIT_API_SECRET → ${LIVEKIT_SECRET:0:8}..."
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

# W4 H0/J1 (#94/#95) — LiveKit 凭证 + URL
# 首次运行生成凭证 + 写入；**已有非空值则跳过**，避免重跑 init 时凭证被轮换导致
# 已部署的 LiveKit server / agent 鉴权失败。需要手工轮换时手动改 .env 或清空再跑。
# （同 PGVECTOR_PASSWORD 模式：`grep -q "^VAR=."` 命中则表示已有值）
#
# LIVEKIT_URL 同步处理：旧 W3 .env 没有这行，verify 在 LIVEKIT_ENABLED=true 时强制要求；
# 不补的话从 W3 升级走 init 后跑 --verify 会报 "LIVEKIT_URL 未设置"。
LIVEKIT_URL_DEFAULT="ws://livekit:7880"
for VAR_NAME in LIVEKIT_API_KEY LIVEKIT_API_SECRET LIVEKIT_URL; do
    case "$VAR_NAME" in
        LIVEKIT_API_KEY)    VAL="$LIVEKIT_KEY" ;;
        LIVEKIT_API_SECRET) VAL="$LIVEKIT_SECRET" ;;
        LIVEKIT_URL)        VAL="$LIVEKIT_URL_DEFAULT" ;;
    esac
    if grep -q "^${VAR_NAME}=." "$ENV_FILE"; then
        # 已有非空值 → 保留（避免滚动凭证 / 覆盖运维改过的 URL）
        :
    elif grep -q "^${VAR_NAME}=" "$ENV_FILE"; then
        # 有 VAR= 但值为空 → 填入默认值
        sed -i.bak "s|^${VAR_NAME}=.*|${VAR_NAME}=${VAL}|" "$ENV_FILE"
    else
        # 完全没这行 → append
        echo "${VAR_NAME}=${VAL}" >> "$ENV_FILE"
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
echo "  docker compose up -d"
echo ""
echo "🎙️  如需开语音 Room（LiveKit）："
echo "  1. 在 .env 把 LIVEKIT_ENABLED=false 改成 true"
echo "  2. docker compose --profile livekit up -d livekit livekit-agent"
echo "  3. 公网部署额外: LIVEKIT_RTC_USE_EXTERNAL_IP=true + 7882/udp 放行"
echo ""
echo "🔍 启动后运行环境检测："
echo "  bash scripts/init-deploy-env.sh --verify"
