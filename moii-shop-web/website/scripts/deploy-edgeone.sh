#!/bin/bash

# EdgeOne 部署脚本 (CLI)
# 使用腾讯云 CLI 部署到 EdgeOne

set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$PROJECT_DIR/out"
DEPLOY_DIR="$PROJECT_DIR/.deploy"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${YELLOW}=== EdgeOne CLI 部署 ===${NC}"

# 检查构建输出
if [ ! -d "$BUILD_DIR" ]; then
  echo -e "${RED}错误: 找不到构建输出目录 ($BUILD_DIR)${NC}"
  echo "请先运行: npm run deploy"
  exit 1
fi

# 1. 检查 CLI 工具
echo -e "${YELLOW}[1/4] 检查腾讯云 CLI${NC}"

if ! command -v coscmd &> /dev/null; then
  echo -e "${RED}未检测到 coscmd (腾讯云 COS CLI)${NC}"
  echo "安装指南: https://cloud.tencent.com/document/product/436/10976"
  echo ""
  echo "快速安装 (Windows PowerShell):"
  echo "  pip install -U cos-python-sdk-v5"
  echo "  pip install -U coscmd"
  exit 1
fi

echo "✅ coscmd: $(coscmd -v)"

# 2. 验证 EdgeOne 配置
echo -e "${YELLOW}[2/4] 验证 EdgeOne 配置${NC}"

if [ ! -f "$HOME/.coscmd/config" ]; then
  echo -e "${YELLOW}未找到 COS 配置，需要初始化${NC}"
  echo ""
  echo "配置步骤:"
  echo "1. 获取腾讯云密钥: https://console.cloud.tencent.com/cam/capi"
  echo "2. 初始化: coscmd config -u"
  echo "3. 填写 SecretId 和 SecretKey"
  echo ""
  exit 1
fi

echo "✅ 配置存在: $HOME/.coscmd/config"

# 3. 本地验证（dry-run）
echo -e "${YELLOW}[3/4] 本地验证${NC}"

FILE_COUNT=$(find "$BUILD_DIR" -type f | wc -l)
SIZE=$(du -sh "$BUILD_DIR" | cut -f1)

echo "📊 部署信息:"
echo "  - 文件数: $FILE_COUNT"
echo "  - 大小: $SIZE"
echo "  - 源: $BUILD_DIR"
echo ""

# 4. 生成部署信息
echo -e "${YELLOW}[4/4] 生成部署配置${NC}"

DEPLOY_INFO="$DEPLOY_DIR/deploy_info.json"
cat > "$DEPLOY_INFO" << EOF
{
  "project": "moii-shop-web",
  "domain": "moii-shop.edgeone.cn",
  "region": "ap-beijing",
  "buildDir": "$BUILD_DIR",
  "buildDate": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "task": "task:#360",
  "branch": "feature/moii-bot8p-website-360-frontend",
  "fileCount": $FILE_COUNT,
  "size": "$SIZE",
  "status": "ready_for_deployment"
}
EOF

echo "✅ 部署配置已生成: $DEPLOY_INFO"
echo ""

# 5. 输出指导
echo -e "${GREEN}=== 部署准备完成 ===${NC}"
echo ""
echo -e "${YELLOW}⚠️  域名配置${NC}"
echo "项目域名未配置。配置步骤:"
echo "1. 在 EdgeOne 控制台创建项目"
echo "2. 添加域名 (如: moii-shop.example.com)"
echo "3. 配置 DNS 解析"
echo "4. 更新本脚本中的 DOMAIN 变量"
echo ""
echo -e "${YELLOW}手动部署指令:${NC}"
echo "1. 配置凭证:"
echo "   coscmd config -u"
echo ""
echo "2. 创建 bucket (如已创建则跳过):"
echo "   coscmd mb cos://moii-shop-web-ap-beijing"
echo ""
echo "3. 上传文件:"
echo "   coscmd upload -r $BUILD_DIR/ /"
echo ""
echo "4. 配置 CDN 加速:"
echo "   - 在 EdgeOne 控制台配置源站"
echo "   - 启用缓存策略"
echo "   - 配置 SSL/TLS"
echo ""

cat "$DEPLOY_INFO"
echo ""
