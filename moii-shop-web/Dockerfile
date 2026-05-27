# bot8p-frontend — 多阶段构建：Node builder + nginx 静态托管
# - 与仓库其他服务一致：${ACR_REGISTRY:-moii}/bot8p-frontend:${IMAGE_TAG:-latest}
# - 与 langgraph-bot8p 同 docker network，通过 nginx 反代 /api/*

# ── Stage 1: 构建 ─────────────────────────────────────────
FROM node:20-alpine AS builder

WORKDIR /app

# 先拷贝 package 锁定依赖以利用 docker 层缓存
COPY package.json package-lock.json* ./

# Tailwind v4 / Vite 6 需要 Node 20+
RUN npm ci --no-audit --no-fund

# 拷贝源码与配置
COPY tsconfig.json tsconfig.app.json tsconfig.node.json vite.config.ts index.html ./
COPY src ./src

# 类型检查 + 生产构建
RUN npm run build


# ── Stage 2: 运行 ─────────────────────────────────────────
FROM nginx:1.27-alpine AS runtime

# 移除默认配置
RUN rm /etc/nginx/conf.d/default.conf

# 拷贝自定义 nginx 配置（SSE 友好）
COPY nginx.conf /etc/nginx/conf.d/bot8p-frontend.conf

# 拷贝构建产物
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 80

# nginx alpine 默认 daemon off
CMD ["nginx", "-g", "daemon off;"]
