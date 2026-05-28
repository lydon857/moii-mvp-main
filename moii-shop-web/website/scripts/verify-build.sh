#!/bin/bash

# 构建验证脚本
# 验证静态导出输出的完整性和正确性

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$PROJECT_DIR/out"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${YELLOW}=== 构建输出验证 ===${NC}"
echo ""

# 检查输出目录
if [ ! -d "$BUILD_DIR" ]; then
  echo -e "${RED}❌ 输出目录不存在: $BUILD_DIR${NC}"
  exit 1
fi

echo -e "${GREEN}✅ 输出目录存在${NC}"

# 1. 文件统计
echo ""
echo -e "${YELLOW}[1/5] 文件统计${NC}"
TOTAL_FILES=$(find "$BUILD_DIR" -type f | wc -l)
HTML_FILES=$(find "$BUILD_DIR" -name "*.html" | wc -l)
JS_FILES=$(find "$BUILD_DIR" -name "*.js" | wc -l)
CSS_FILES=$(find "$BUILD_DIR" -name "*.css" | wc -l)
SIZE=$(du -sh "$BUILD_DIR" | cut -f1)

echo "  总文件数: $TOTAL_FILES"
echo "  HTML 文件: $HTML_FILES"
echo "  JavaScript 文件: $JS_FILES"
echo "  CSS 文件: $CSS_FILES"
echo "  总大小: $SIZE"

# 2. 关键文件检查
echo ""
echo -e "${YELLOW}[2/5] 关键文件检查${NC}"
CRITICAL_FILES=("index.html" "404.html" "_next/static")
for file in "${CRITICAL_FILES[@]}"; do
  if [ -e "$BUILD_DIR/$file" ]; then
    echo -e "  ${GREEN}✅${NC} $file"
  else
    echo -e "  ${RED}❌${NC} $file"
  fi
done

# 3. HTML 有效性检查
echo ""
echo -e "${YELLOW}[3/5] HTML 页面检查${NC}"
for html_file in $(find "$BUILD_DIR" -name "*.html" -type f | head -5); do
  FILE_SIZE=$(stat -f%z "$html_file" 2>/dev/null || stat -c%s "$html_file" 2>/dev/null)
  LINES=$(wc -l < "$html_file")
  REL_PATH="${html_file#$BUILD_DIR/}"
  echo "  $REL_PATH ($LINES 行, $FILE_SIZE 字节)"
done

# 4. 依赖检查
echo ""
echo -e "${YELLOW}[4/5] Next.js 静态资源检查${NC}"
if [ -d "$BUILD_DIR/_next/static" ]; then
  STATIC_SIZE=$(du -sh "$BUILD_DIR/_next/static" | cut -f1)
  STATIC_FILES=$(find "$BUILD_DIR/_next/static" -type f | wc -l)
  echo -e "  ${GREEN}✅${NC} _next/static ($STATIC_FILES 文件, $STATIC_SIZE)"
else
  echo -e "  ${RED}❌${NC} _next/static 不存在"
fi

# 5. 部署检查
echo ""
echo -e "${YELLOW}[5/5] 部署就绪检查${NC}"

CHECKS=(
  "HTML页面存在:$HTML_FILES"
  "静态资源完整:$([ -d "$BUILD_DIR/_next/static" ] && echo '✅' || echo '❌')"
  "404页面:$([ -f "$BUILD_DIR/404.html" ] && echo '✅' || echo '❌')"
  "无Node模块:$([ -d "$BUILD_DIR/node_modules" ] && echo '❌' || echo '✅')"
)

for check in "${CHECKS[@]}"; do
  IFS=':' read -r name status <<< "$check"
  echo "  $status $name"
done

# 总结
echo ""
echo -e "${GREEN}=== 验证完成 ===${NC}"
echo ""
echo "部署数据:"
echo "  输出目录: $BUILD_DIR"
echo "  总大小: $SIZE"
echo "  文件数: $TOTAL_FILES"
echo ""
echo "本地测试:"
echo "  npm run start"
echo ""
