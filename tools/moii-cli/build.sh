#!/bin/bash
# ── moii-cli 跨平台构建 ──
# 用法:
#   bash tools/moii-cli/build.sh              # 构建 5 平台二进制到 dist/
#   bash tools/moii-cli/build.sh linux        # 只构建 linux/amd64
#
# 输出: tools/moii-cli/dist/moii-cli-<os>-<arch>[.exe]

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$SCRIPT_DIR"

DIST="$SCRIPT_DIR/dist"
mkdir -p "$DIST"

# ── 把项目根的 docker-compose.yaml 复制到 assets/，保证 embed 同步 ──
COMPOSE_SRC="$PROJECT_ROOT/docker-compose.yaml"
COMPOSE_DST="$SCRIPT_DIR/internal/assets/docker-compose.yaml"
if [ ! -f "$COMPOSE_SRC" ]; then
    echo "❌ 找不到 $COMPOSE_SRC"
    exit 1
fi
cp "$COMPOSE_SRC" "$COMPOSE_DST"
echo "  ↻ 同步 docker-compose.yaml → assets/ ($(du -h "$COMPOSE_DST" | cut -f1))"

# ── 同步 compose 引用的 bind-mount 文件到 assets/files/，保证 install 时一并写出 ──
FILES_DST="$SCRIPT_DIR/internal/assets/files"
rm -rf "$FILES_DST"
mkdir -p "$FILES_DST/postgres-init" \
         "$FILES_DST/nginx/conf.d" \
         "$FILES_DST/ssrf_proxy" \
         "$FILES_DST/volumes/sandbox/conf"

cp "$PROJECT_ROOT/postgres-init/"*.sql                "$FILES_DST/postgres-init/"
cp "$PROJECT_ROOT/nginx/nginx.conf.template"          "$FILES_DST/nginx/"
cp "$PROJECT_ROOT/nginx/proxy.conf.template"          "$FILES_DST/nginx/"
cp "$PROJECT_ROOT/nginx/https.conf.template"          "$FILES_DST/nginx/"
cp "$PROJECT_ROOT/nginx/docker-entrypoint.sh"         "$FILES_DST/nginx/"
cp "$PROJECT_ROOT/nginx/conf.d/default.conf"          "$FILES_DST/nginx/conf.d/"
cp "$PROJECT_ROOT/nginx/conf.d/default.conf.template" "$FILES_DST/nginx/conf.d/"
cp "$PROJECT_ROOT/ssrf_proxy/squid.conf.template"     "$FILES_DST/ssrf_proxy/"
cp "$PROJECT_ROOT/ssrf_proxy/docker-entrypoint.sh"    "$FILES_DST/ssrf_proxy/"
cp "$PROJECT_ROOT/volumes/sandbox/conf/config.yaml"   "$FILES_DST/volumes/sandbox/conf/"
echo "  ↻ 同步部署文件 → assets/files/ ($(find "$FILES_DST" -type f | wc -l | tr -d ' ') 个)"

# 从 main.go 抠版本号（const Version = "x.y.z"）
VERSION=$(grep -E '^const Version = ' main.go | sed -E 's/.*"([^"]+)".*/\1/')

# 平台矩阵 [GOOS GOARCH suffix]
PLATFORMS=(
    "linux amd64 "
    "linux arm64 "
    "darwin amd64 "
    "darwin arm64 "
    "windows amd64 .exe"
)

# 可选过滤参数
FILTER="${1:-}"

# 通用 ldflags：去掉 debug 信息，二进制小一半
LDFLAGS="-s -w -X main.BuildTime=$(date -u +%Y-%m-%dT%H:%M:%SZ)"

echo ""
echo "========================================"
echo " moii-cli 构建 v$VERSION"
echo " 输出: $DIST"
echo "========================================"
echo ""

for spec in "${PLATFORMS[@]}"; do
    read -r goos goarch suffix <<< "$spec"
    if [ -n "$FILTER" ] && [ "$FILTER" != "$goos" ] && [ "$FILTER" != "${goos}/${goarch}" ]; then
        continue
    fi
    out="$DIST/moii-cli-${goos}-${goarch}${suffix}"
    printf "  → %-30s ... " "$(basename "$out")"
    GOOS="$goos" GOARCH="$goarch" CGO_ENABLED=0 \
        go build -trimpath -ldflags "$LDFLAGS" -o "$out" .
    size=$(du -h "$out" | cut -f1)
    echo "✅ $size"
done

echo ""
echo "========================================"
echo " ✅ 完成 — 产物在 $DIST"
echo "========================================"
echo ""
ls -lh "$DIST" 2>/dev/null
