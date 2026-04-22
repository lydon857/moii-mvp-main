#!/bin/bash
# ── 墨一(MOOI) 测试服务器拉镜像 + 重启 ──
# 用法（在测试服务器上）:
#   bash scripts/release-pull.sh             # 拉 .env 里 IMAGE_TAG 指定的版本
#   bash scripts/release-pull.sh v0.3.10     # 拉指定版本
#   bash scripts/release-pull.sh --check     # 只检查远端有没有新版本，不拉
#
# 阿里云 ECS 优化：把 .env 里的 ACR_REGISTRY 换成 -vpc 域名走内网

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

# ── 选 env 文件：优先 .env.production，否则 .env ──
ENV_FILE=".env.production"
[ ! -f "$ENV_FILE" ] && ENV_FILE=".env"
if [ ! -f "$ENV_FILE" ]; then
    echo "❌ .env / .env.production 都不存在"
    exit 1
fi
# shellcheck disable=SC2046
export $(grep -E "^(ACR_REGISTRY|ACR_USERNAME|IMAGE_TAG)=" "$ENV_FILE" | xargs)

if [ -z "${ACR_REGISTRY:-}" ]; then
    echo "❌ ACR_REGISTRY 未配置（应在 $ENV_FILE 里）"
    exit 1
fi

CHECK_ONLY=0
ARG_TAG=""
for a in "$@"; do
    case "$a" in
        --check) CHECK_ONLY=1 ;;
        *) [ -z "$ARG_TAG" ] && ARG_TAG="$a" ;;
    esac
done

TAG="${ARG_TAG:-${IMAGE_TAG:-latest}}"
REG_HOST="$(echo "$ACR_REGISTRY" | cut -d/ -f1)"

echo "========================================"
echo " ACR: $ACR_REGISTRY"
echo " Tag: $TAG"
echo " Mode: $([ "$CHECK_ONLY" = "1" ] && echo check-only || echo pull+up)"
echo "========================================"

# ── 1. 检查远端 tag 是否存在 ──
echo ""
echo "[1/3] 查询远端镜像..."
for repo in api-server langgraph-server; do
    LOCAL_DIGEST=$(docker image inspect "${ACR_REGISTRY}/${repo}:${TAG}" \
        --format '{{index .RepoDigests 0}}' 2>/dev/null | cut -d@ -f2 || echo "none")
    REMOTE_DIGEST=$(docker manifest inspect "${ACR_REGISTRY}/${repo}:${TAG}" 2>/dev/null \
        | grep -o '"digest":"sha256:[^"]*"' | head -1 | cut -d'"' -f4 || echo "none")

    if [ "$REMOTE_DIGEST" = "none" ]; then
        echo "  ❌ ${repo}:${TAG} 远端不存在"
        exit 1
    elif [ "$LOCAL_DIGEST" = "$REMOTE_DIGEST" ]; then
        echo "  ✅ ${repo}:${TAG} 已是最新（${REMOTE_DIGEST:7:12}）"
    else
        echo "  ⬇️  ${repo}:${TAG} 有更新（local: ${LOCAL_DIGEST:7:12} → remote: ${REMOTE_DIGEST:7:12}）"
    fi
done

if [ "$CHECK_ONLY" = "1" ]; then
    echo ""
    echo "✅ 检查完成（--check 模式不拉镜像）"
    exit 0
fi

# ── 2. 拉镜像 ──
echo ""
echo "[2/3] 拉镜像..."
docker compose --env-file "$ENV_FILE" pull \
    api-server-billing api-server-maintenance api-server-menu \
    api-server-memory api-server-user \
    langgraph-moii langgraph-bot8p

# ── 3. 重启容器（只重启镜像变化的服务）──
echo ""
echo "[3/3] 重启容器..."
docker compose --env-file "$ENV_FILE" up -d \
    api-server-billing api-server-maintenance api-server-menu \
    api-server-memory api-server-user \
    langgraph-moii langgraph-bot8p

echo ""
echo "========================================"
echo " ✅ 部署完成"
echo "========================================"
echo ""
echo " 验证健康（需要先补 init-deploy-env.sh 的探针清单）:"
echo "   bash scripts/init-deploy-env.sh --verify"
echo ""
echo " 查看日志:"
echo "   docker compose logs -f langgraph-moii"
echo ""
