# 🚀 EdgeOne 部署快速指南

## 状态：✅ 部署就绪

**项目**: MOII 店长官网 (task:#360)  
**框架**: Next.js 14 静态导出  
**输出大小**: 798K | **文件数**: 20 | **HTML**: 3页  
**日期**: 2026-05-26

---

## 📋 检查清单

- ✅ TypeScript 类型检查通过
- ✅ 生产构建成功
- ✅ 静态输出完整 (out/ 目录)
- ✅ 所有关键文件存在
- ✅ 无依赖错误

---

## 🎯 快速部署步骤

### 第 1 步：本地验证（必须）

```bash
cd moii-shop-web/website

# 验证构建
npm run verify:build

# 本地测试
npm run start
# 访问 http://localhost:3590
```

**预期结果**: 页面正常加载，所有样式和组件显示正确。

### 第 2 步：准备 EdgeOne 环境（手动）

1. **登录腾讯云控制台**
   - https://console.cloud.tencent.com/edgeone

2. **创建项目**
   - 项目名: moii-shop-web
   - 地区: 中国大陆

3. **配置域名**（稍后可更新）
   - 示例: moii-shop.example.com

4. **记录信息**
   - EdgeOne 项目 ID
   - COS Bucket 名称
   - 源站域名

### 第 3 步：配置本地 CLI（可选）

如果使用 `npm run deploy:edgeone` 自动部署：

```powershell
# Windows PowerShell
pip install -U coscmd

# 配置凭证
coscmd config -u
# 输入: SecretId, SecretKey, Region (ap-beijing)
```

### 第 4 步：部署到 EdgeOne

#### 方式 A：手动上传（推荐新手）

```bash
# 1. 创建 Bucket
coscmd mb cos://moii-shop-web-prod-ap-beijing

# 2. 上传文件
coscmd upload -r out/ /

# 3. 验证上传
coscmd ls /
```

#### 方式 B：自动脚本（需 CLI 配置）

```bash
npm run deploy:edgeone
```

### 第 5 步：配置 CDN（在 EdgeOne 控制台）

**缓存策略**:
```
路径规则          | TTL     | 说明
~* \.html$        | 3600s   | HTML (1小时)
/_next/static/    | 86400s  | JS/CSS (1天)
/                 | 300s    | 默认 (5分钟)
```

**HTTPS 设置**:
- 启用 HTTPS 重定向
- 配置 SSL 证书 (自动申请)

**源站配置**:
- 源站类型: 对象存储
- 源站地址: moii-shop-web-prod-ap-beijing.cos.ap-beijing.myqcloud.com

---

## 📂 文件结构

```
moii-shop-web/website/
├── out/                      # ← 部署输出目录
│   ├── index.html           # 主页 (37KB)
│   ├── 404.html             # 404 页面
│   └── _next/static/        # 静态资源 (714KB)
│       ├── chunks/          # JS chunks
│       └── css/             # CSS 文件
├── scripts/
│   ├── deploy.sh            # 本地部署脚本
│   ├── deploy-edgeone.sh    # EdgeOne 部署脚本
│   └── verify-build.sh      # 验证脚本
├── docs/DEPLOYMENT.md       # 完整部署文档
├── .edgeonerc               # 部署配置 (需填写)
├── DEPLOY_QUICKSTART.md     # 本文件
└── package.json             # 新增部署命令
```

---

## 🔧 npm 命令

```bash
# 构建
npm run build              # 生产构建 → out/

# 验证
npm run verify:build       # 检查构建输出完整性

# 部署
npm run deploy             # 本地自动化部署流程
npm run deploy:edgeone     # EdgeOne 自动部署 (需 CLI)

# 本地测试
npm run start              # 启动服务 (port 3590)
npm run dev                # 开发模式
npm run lint               # 代码检查
npm run typecheck          # 类型检查
```

---

## 💾 部署配置文件

### `.edgeonerc` - EdgeOne 配置

编辑此文件配置项目信息：

```bash
# 必填项
PROJECT_NAME=moii-shop-web
REGION=ap-beijing

# 可选项（配置后取消注释）
# DOMAIN=moii-shop.edgeone.cn
# ENVIRONMENT=production
```

### `.deploy/deploy_info.json` - 部署信息

自动生成，包含：
- 构建统计
- 文件清单
- 部署指令
- 关键步骤

---

## 📊 构建统计

| 指标 | 值 |
|------|-----|
| 框架 | Next.js 14 |
| 输出类型 | 静态导出 |
| 总大小 | 798K |
| HTML 页面 | 3 个 |
| JavaScript | 14 个 chunks |
| CSS | 1 个文件 |
| 静态资源 | 714K |
| 首屏 JS | 91.6K |

---

## 🌐 部署后验证

### 访问网站

```bash
# 本地
http://localhost:3590

# EdgeOne (配置域名后)
https://moii-shop.example.com
```

### 检查关键资源

```bash
# HTML 页面
curl https://moii-shop.example.com/

# 静态资源
curl https://moii-shop.example.com/_next/static/...

# 404 页面
curl https://moii-shop.example.com/nonexistent
```

### 性能指标

在 EdgeOne 控制台查看：
- 访问统计
- 带宽使用
- 缓存命中率
- 源站请求数
- 错误率

---

## ⚠️ 常见问题

### Q: 部署后页面样式丢失？

**A**: 检查 `_next/static/` 是否上传：
```bash
coscmd ls /_next/static/
```

### Q: 如何更新页面内容？

**A**: 编辑源代码 → npm run build → 重新上传
```bash
npm run build
coscmd upload -r out/ /
```

### Q: 如何回滚到上一个版本？

**A**: 使用备份恢复：
```bash
cp -r .deploy/backups/out_YYYYMMDD/* out/
coscmd upload -r out/ /
```

### Q: CDN 缓存如何清除？

**A**: 在 EdgeOne 控制台：
- 缓存管理 → 缓存清除
- 选择文件或目录
- 提交清除请求

---

## 📚 完整文档

详细信息参考：
- **部署指南**: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- **配置说明**: [.edgeonerc](.edgeonerc)
- **脚本代码**: [scripts/](scripts/)

---

## 📞 后续步骤

1. ✅ 完成本地构建验证 ← **现在**
2. ⏳ 在 EdgeOne 控制台配置项目
3. ⏳ 配置项目域名和 DNS
4. ⏳ 部署到 EdgeOne
5. ⏳ 验证部署成功

---

**关联任务**: task:#360 - 店长官网骨架 + 部署  
**分支**: feature/moii-bot8p-website-360-frontend  
**更新时间**: 2026-05-26

