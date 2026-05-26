#!/bin/bash
# ── 墨一(MOOI) 发布打包脚本 ──
# 用法:
#   bash scripts/release.sh              # 自动版本号 v0.3.1
#   bash scripts/release.sh v0.4.0       # 指定版本号
#   bash scripts/release.sh --current    # 只显示当前版本号

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

VERSION_FILE="$PROJECT_ROOT/VERSION"
RELEASE_DIR="$PROJECT_ROOT/release"

# ── 读取/管理版本号 ──
current_version() {
    if [ -f "$VERSION_FILE" ]; then
        cat "$VERSION_FILE" | tr -d '[:space:]'
    else
        echo "v0.1.0"
    fi
}

bump_patch() {
    local ver="$1"
    local prefix=""
    [[ "$ver" == v* ]] && prefix="v" && ver="${ver:1}"
    IFS='.' read -r major minor patch <<< "$ver"
    patch=$((patch + 1))
    echo "${prefix}${major}.${minor}.${patch}"
}

if [ "${1:-}" = "--current" ]; then
    echo "$(current_version)"
    exit 0
fi

# ── 参数解析：--force 与版本号可任意顺序 ──
FORCE=0
ARG_VERSION=""
for a in "$@"; do
    case "$a" in
        --force) FORCE=1 ;;
        --current) ;;  # 已在上面处理
        *) [ -z "$ARG_VERSION" ] && ARG_VERSION="$a" ;;
    esac
done

# 确定版本号
if [ -n "$ARG_VERSION" ]; then
    VERSION="$ARG_VERSION"
else
    PREV=$(current_version)
    VERSION=$(bump_patch "$PREV")
    echo "上一版本: $PREV → 自动递增: $VERSION"
fi

ZIPNAME="moii-deploy-${VERSION}.zip"
# 用 mktemp -d 拿到独占临时目录，避免同名 $$ 冲突
STAGING="$(mktemp -d -t moii-release-XXXXXX)"
# 任何退出路径（正常/失败/Ctrl-C）都清理 staging
trap 'rm -rf "$STAGING"' EXIT INT TERM

echo ""
echo "========================================"
echo " 墨一(MOOI) 发布打包"
echo " 版本: $VERSION"
echo " 分支: $(git branch --show-current)"
echo " 提交: $(git rev-parse --short HEAD)"
echo "========================================"
echo ""

# ── 检查 .env.production 存在 ──
if [ ! -f "$PROJECT_ROOT/.env.production" ]; then
    echo "❌ .env.production 不存在"
    exit 1
fi

# ── 检查工作区干净（git archive HEAD 会丢弃未提交改动） ──
DIRTY=0
# 排除 VERSION（本脚本副作用修改）和 release/（产物目录）
TRACKED_DIRTY=$(git diff --name-only HEAD -- 2>/dev/null | grep -v -E '^(VERSION|release/)' || true)
if [ -n "$TRACKED_DIRTY" ]; then
    DIRTY=1
fi
UNTRACKED=$(git ls-files --others --exclude-standard | grep -v -E '^(VERSION|release/)' || true)
if [ -n "$UNTRACKED" ]; then
    DIRTY=1
fi

if [ "$DIRTY" = "1" ]; then
    if [ "$FORCE" != "1" ]; then
        echo "❌ 工作区有未提交改动，git archive HEAD 会丢弃它们"
        echo "   → 先 git commit，或加 --force 确认打 HEAD 版本"
        echo ""
        git status --short | grep -v -E '^\?\? (VERSION|release/)'
        exit 1
    fi
    echo "⚠️  工作区有未提交改动，--force 跳过（打包版本 = HEAD，未提交改动不会进入 zip）"
fi

# ── 导出代码 ──
echo "[1/4] 导出代码..."
mkdir -p "$STAGING"
git archive --format=tar HEAD | tar -C "$STAGING" -xf -

# 清理非发布文件
rm -rf "$STAGING/日志文档" "$STAGING/方案文档" "$STAGING/已交付文档" \
       "$STAGING/工作计划" "$STAGING/MOII_方案_V2.0.md" \
       "$STAGING/.claude" "$STAGING/volumes"
find "$STAGING" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
find "$STAGING" -name "*.pyc" -delete 2>/dev/null || true
find "$STAGING" -name ".DS_Store" -delete 2>/dev/null || true
# .env.example 虽然 tracked，但按 "zip 只留 .env.production" 规则剔除
# 本地 .env 不进 zip（本来就 gitignore）
rm -f "$STAGING/.env.example" "$STAGING/.env"

# ── 排除前端 / 桌宠 / 营销 web（v0.3.76 起，5/26 加）──
# docker-compose.yaml + override 0 引用以下目录，它们各自独立部署：
#   desktop-pet/    — Qt 桌宠端，跟桌面机器人一起部署到网吧 Windows 机器
#   chatmoii/       — Vue 业务前端，编译进 desktop-pet/dist/ 走桌宠
#   moii-user-web/  — Next.js C 端官网，部署到 EdgeOne Pages
#   moii-shop-web/  — Next.js 店长营销官网，部署到 EdgeOne Pages
#   moii-web/       — 旧静态官网（demo.mp4 52MB + voice-demo.mp4 14MB）
#   webapp-conversation/ — Dify 老前端，docker-compose 已 0 引用
# 服务器 release zip 是 docker compose up 用的，只要 server-side 代码（api-server +
# langgraph-server + knowledge-base + scripts + docker-compose + .env.production）。
# 删完节省 ~150MB
rm -rf "$STAGING/desktop-pet" \
       "$STAGING/chatmoii" \
       "$STAGING/moii-user-web" \
       "$STAGING/moii-shop-web" \
       "$STAGING/moii-web" \
       "$STAGING/webapp-conversation"

# ── 处理 docker-compose.yaml：剔除 ACR image tag，让 zip 部署必走源码 build ──
# release-push.sh 推 ACR 用源文件（保留 image:），zip 仅用 build:
COMPOSE_PATH="$STAGING/docker-compose.yaml"
if [ -f "$COMPOSE_PATH" ]; then
    # 删除 moii 自有镜像（api-server / langgraph-server）的 image: 行
    # 保留第三方（dify/redis/postgres 等）image:
    sed -i.bak -E '/^[[:space:]]+image: \$\{ACR_REGISTRY:-moii\}\/(api-server|langgraph-server):\$\{IMAGE_TAG:-latest\}$/d' "$COMPOSE_PATH"
    rm -f "$COMPOSE_PATH.bak"
fi

# ── 复制 .env.production（原样保留，不改名、不生成 .env.example）──
echo "[2/4] 复制 .env.production（原样保留，不改名）..."
cp "$PROJECT_ROOT/.env.production" "$STAGING/.env.production"

# ── 写入版本信息 ──
echo "[3/4] 写入版本信息..."
echo "$VERSION" > "$STAGING/VERSION"
# 复制到各 build context（Dockerfile COPY . . 后位于 /app/VERSION，供 /health 读取）
[ -d "$STAGING/langgraph-server" ] && echo "$VERSION" > "$STAGING/langgraph-server/VERSION"
[ -d "$STAGING/api-server" ] && echo "$VERSION" > "$STAGING/api-server/VERSION"
# 一键更新脚本放到 zip 根（强制 CRLF：git archive 不认 .gitattributes 的 eol=crlf）
if [ -f "$STAGING/scripts/update.bat" ]; then
    cp "$STAGING/scripts/update.bat" "$STAGING/update.bat"
    perl -i -pe 's/\r?\n$/\r\n/' "$STAGING/update.bat" "$STAGING/scripts/update.bat"
fi
cat > "$STAGING/RELEASE_INFO" <<RELEASE
版本: $VERSION
分支: $(git branch --show-current)
提交: $(git rev-parse --short HEAD)
时间: $(date '+%Y-%m-%d %H:%M:%S')
打包人: $(git config user.name)
RELEASE

# ── 打 zip ──
echo "[4/4] 打包 zip..."
mkdir -p "$RELEASE_DIR"
ZIPPATH="$RELEASE_DIR/$ZIPNAME"
# 先删掉同名旧 zip；否则 zip -qr 会把新文件"并入"旧归档，残留上一次的过期条目
rm -f "$ZIPPATH"
(cd "$STAGING" && zip -qr "$ZIPPATH" . \
    -x "*.pyc" "*__pycache__*" "*.DS_Store")

# staging 由 trap 统一清理，这里不重复 rm -rf

# 更新 VERSION 文件
echo "$VERSION" > "$VERSION_FILE"

SIZE=$(du -h "$ZIPPATH" | cut -f1)

echo ""
echo "========================================"
echo " ✅ 打包完成"
echo " 文件: release/$ZIPNAME"
echo " 大小: $SIZE"
echo " 版本: $VERSION (已写入 VERSION 文件)"
echo "========================================"
echo ""
echo " 部署步骤:"
echo "   1. 解压到服务器"
echo "   2. 检查 .env.production 中的密钥配置"
echo "   3. 运行 .\\scripts\\deploy-windows.bat（Windows）"
echo "      或 bash scripts/init-deploy-env.sh（Linux）"
echo "   4. docker compose --env-file .env.production up -d"
echo ""
