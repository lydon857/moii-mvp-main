#!/bin/bash
# ── 墨一(MOOI) 镜像构建 + 推送阿里云 ACR ──
# 用法:
#   bash scripts/release-push.sh                 # 用 VERSION 文件里的版本号
#   bash scripts/release-push.sh v0.3.10         # 指定 tag
#   bash scripts/release-push.sh --no-push       # 只 build 不 push（本地验证）

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

# ── 加载 .env.production 里的 ACR_* 变量 ──
if [ ! -f "$PROJECT_ROOT/.env.production" ]; then
    echo "❌ .env.production 不存在"
    exit 1
fi
# shellcheck disable=SC2046
export $(grep -E "^(ACR_REGISTRY|ACR_USERNAME)=" "$PROJECT_ROOT/.env.production" | xargs)

if [ -z "${ACR_REGISTRY:-}" ]; then
    echo "❌ ACR_REGISTRY 未配置（应在 .env.production 里）"
    exit 1
fi

# ── 参数解析 ──
PUSH=1
ARG_TAG=""
for a in "$@"; do
    case "$a" in
        --no-push) PUSH=0 ;;
        *) [ -z "$ARG_TAG" ] && ARG_TAG="$a" ;;
    esac
done

# ── tag ──
if [ -n "$ARG_TAG" ]; then
    TAG="$ARG_TAG"
elif [ -f "$PROJECT_ROOT/VERSION" ]; then
    TAG=$(cat "$PROJECT_ROOT/VERSION" | tr -d '[:space:]')
else
    TAG="latest"
fi

echo ""
echo "========================================"
echo " 镜像构建 + 推送"
echo " ACR: $ACR_REGISTRY"
echo " Tag: $TAG"
echo " Push: $([ "$PUSH" = "1" ] && echo yes || echo no)"
echo "========================================"
echo ""

# ── 镜像清单：[本地名]:[远端 repo] ──
IMAGES=(
    "api-server:api-server"
    "langgraph-server:langgraph-server"
)

# ── 复制 VERSION 到各 build context（容器内 /app/VERSION 供 /health 读取）──
for ctx in api-server langgraph-server; do
    if [ -d "$PROJECT_ROOT/$ctx" ]; then
        echo "$TAG" > "$PROJECT_ROOT/$ctx/VERSION"
    fi
done

# ── 多架构构建：店端 Windows/Linux x86 是 amd64，Mac M 系列是 arm64 ──
PLATFORMS="linux/amd64,linux/arm64"
REG_HOST="$(echo "$ACR_REGISTRY" | cut -d/ -f1)"

if [ "$PUSH" = "1" ]; then
    echo "[1/2] 多架构构建 + 推送 ($PLATFORMS)..."
    echo "      假设已 docker login $REG_HOST"
    echo "      未登录请先执行: docker login --username=$ACR_USERNAME $REG_HOST"
    echo ""
    # buildx 多架构必须 --push 直推（本地 docker 一次只能存一种架构）
    docker buildx build --platform "$PLATFORMS" \
        -t "${ACR_REGISTRY}/api-server:${TAG}" \
        -t "${ACR_REGISTRY}/api-server:latest" \
        --push ./api-server
    docker buildx build --platform "$PLATFORMS" \
        -t "${ACR_REGISTRY}/langgraph-server:${TAG}" \
        -t "${ACR_REGISTRY}/langgraph-server:latest" \
        --push ./langgraph-server
else
    echo "[1/2] 本地单架构构建（--no-push，仅当前机器架构）..."
    docker build -t "${ACR_REGISTRY}/api-server:${TAG}" \
                 -t "${ACR_REGISTRY}/api-server:latest" \
                 ./api-server
    docker build -t "${ACR_REGISTRY}/langgraph-server:${TAG}" \
                 -t "${ACR_REGISTRY}/langgraph-server:latest" \
                 ./langgraph-server
    echo ""
    echo "[2/2] 跳过推送（--no-push）"
fi

echo ""
echo "========================================"
echo " ✅ 完成"
echo "========================================"
echo ""
if [ "$PUSH" = "1" ]; then
    echo " 测试服务器拉取:"
    echo "   docker login $(echo "$ACR_REGISTRY" | cut -d/ -f1) -u $ACR_USERNAME"
    echo "   docker compose --env-file .env.production pull \\"
    echo "     api-server-billing api-server-maintenance api-server-menu \\"
    echo "     api-server-memory api-server-user \\"
    echo "     langgraph-moii langgraph-bot8p"
    echo "   docker compose --env-file .env.production up -d"
fi
echo ""
