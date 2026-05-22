# moii-user-web

MOII 用户官网 — 落地页 / 产品介绍 / 注册引流。

**Task**: [MOII-359](https://rd.sdtads.com) (task_number=545)
**Status**: Phase 2a (骨架 + 3 路由静态) — Phase 2b/c 待续

## 路由

| 路由 | 用途 |
|---|---|
| `/` | 落地页 — Hero + 4 Feature + 用户引言 + CTA |
| `/about` | 产品介绍 — 故事 + 4 场景 + 团队 + FAQ |
| `/login` | 登录入口（Phase 2c 接 supabase magic link）|

详见 [DESIGN.md](./DESIGN.md)。

## 本地开发

需要 Node.js ≥ 20 + pnpm。

```bash
pnpm install
pnpm dev          # http://localhost:3000
pnpm build        # next build → standalone
pnpm start        # 跑 production
pnpm typecheck    # tsc --noEmit
pnpm lint         # next lint
```

## 部署

### EdgeOne Pages（task AC-3）

- Build command: `pnpm install && pnpm build`
- Output dir: `.next`
- Node version: 20

### 环境变量（Phase 2c 引入）

```bash
NEXT_PUBLIC_SUPABASE_URL=https://peimmclwkgoxoxbhqrud.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=<supabase anon key>
NEXT_PUBLIC_CHAT_URL=https://chat.moii.app  # 注册成功后 redirect 目标
```

## 技术栈

- Next.js 14 App Router + React 18
- TypeScript strict mode
- Tailwind CSS 3.4 + 自定义 colors / fonts tokens (`tailwind.config.ts`)
- Inter + 系统中文字体（PingFang SC / Microsoft YaHei fallback）
- 部署：EdgeOne Pages + 自定义域名

不用：Redux / 状态管理（无复杂状态），CMS（文案直接放代码），analytics（5/31 后接）。

## 后续 PR

- **PR-B (Phase 2c+2d)**：supabase auth + magic link + EdgeOne 部署配置 + a11y 测试
