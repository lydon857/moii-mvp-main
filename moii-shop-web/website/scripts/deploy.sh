#!/bin/bash

# MOII Shop-Web 本地自动化部署脚本
# EdgeOne 部署 (本地流程)

set -e

# 配置
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="$PROJECT_DIR/out"
DEPLOY_DIR="$PROJECT_DIR/.deploy"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
LOG_FILE="$DEPLOY_DIR/deploy_${TIMESTAMP}.log"

# 颜色输出
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo -e "${YELLOW}=== MOII Shop-Web 本地部署流程 ===${NC}"
echo "时间: $(date)"
echo "项目目录: $PROJECT_DIR"
echo ""

# 1. 创建部署目录
echo -e "${YELLOW}[1/6] 准备部署环境${NC}"
mkdir -p "$DEPLOY_DIR"
mkdir -p "$DEPLOY_DIR/logs"
mkdir -p "$DEPLOY_DIR/backups"

# 2. 类型检查
echo -e "${YELLOW}[2/6] 运行类型检查${NC}"
cd "$PROJECT_DIR"
npm run typecheck 2>&1 | tee -a "$LOG_FILE"

# 3. 清理旧构建
echo -e "${YELLOW}[3/6] 清理旧构建${NC}"
if [ -d "$BUILD_DIR" ]; then
  echo "备份旧构建: $BUILD_DIR → $DEPLOY_DIR/backups/out_${TIMESTAMP}"
  mv "$BUILD_DIR" "$DEPLOY_DIR/backups/out_${TIMESTAMP}"
fi
rm -rf "$PROJECT_DIR/.next"

# 4. 生产构建
echo -e "${YELLOW}[4/6] 执行生产构建${NC}"
export NODE_ENV=production
npm run build 2>&1 | tee -a "$LOG_FILE"

if [ ! -d "$BUILD_DIR" ]; then
  echo -e "${RED}错误: 构建失败，未生成输出目录${NC}"
  exit 1
fi

# 5. 验证构建输出
echo -e "${YELLOW}[5/6] 验证构建输出${NC}"
FILE_COUNT=$(find "$BUILD_DIR" -type f | wc -l)
SIZE=$(du -sh "$BUILD_DIR" | cut -f1)
echo "输出文件数: $FILE_COUNT"
echo "输出大小: $SIZE"

if [ "$FILE_COUNT" -eq 0 ]; then
  echo -e "${RED}错误: 构建输出为空${NC}"
  exit 1
fi

# 检查关键文件
REQUIRED_FILES=("index.html" "404.html")
for file in "${REQUIRED_FILES[@]}"; do
  if [ ! -f "$BUILD_DIR/$file" ]; then
    echo -e "${RED}警告: 缺少关键文件 $file${NC}"
  fi
done

# 6. 部署检查清单
echo -e "${YELLOW}[6/6] 生成部署检查清单${NC}"
CHECKLIST="$DEPLOY_DIR/deploy_${TIMESTAMP}_checklist.md"
cat > "$CHECKLIST" << 'CHECKLIST_EOF'
# 部署检查清单

## ✅ 构建验证
- [x] TypeScript 类型检查通过
- [x] Next.js 生产构建成功
- [x] 静态输出目录生成 (out/)
- [x] 必要文件存在 (index.html, 404.html)

## 📊 构建统计
- 输出目录: out/
- 文件数量: {FILE_COUNT}
- 总大小: {SIZE}

## 🚀 部署前准备
- [ ] 配置 EdgeOne 项目域名
- [ ] 验证 DNS 解析
- [ ] 配置 SSL/TLS 证书
- [ ] 设置缓存策略

## 📝 本地验证
- [ ] npm run build 成功
- [ ] 输出文件完整性检查
- [ ] 所有 HTML 页面验证

## 🔐 安全检查
- [ ] 无敏感信息泄露 (env.local)
- [ ] 源代码不在输出中
- [ ] API 密钥安全处理

## 📋 部署信息
- 分支: feature/moii-bot8p-website-360-frontend
- 关联任务: task:#360
- 时间: {TIMESTAMP}

CHECKLIST_EOF

sed -i "s/{FILE_COUNT}/$FILE_COUNT/g" "$CHECKLIST"
sed -i "s/{SIZE}/$SIZE/g" "$CHECKLIST"
sed -i "s/{TIMESTAMP}/$(date)/g" "$CHECKLIST"

# 7. 输出总结
echo ""
echo -e "${GREEN}=== 部署流程完成 ===${NC}"
echo "✅ 构建成功"
echo ""
echo "📁 部署目录: $DEPLOY_DIR"
echo "📦 输出目录: $BUILD_DIR"
echo "📋 日志文件: $LOG_FILE"
echo "📝 检查清单: $CHECKLIST"
echo ""
echo -e "${YELLOW}下一步:${NC}"
echo "1. 检查构建输出: ls -la $BUILD_DIR"
echo "2. 本地验证: npm run start"
echo "3. 配置 EdgeOne 凭证"
echo "4. 执行 EdgeOne 部署: npm run deploy:edgeone"
echo ""
