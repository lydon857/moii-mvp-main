# moii-user-web 用户官网设计文档

**Task**: MOII-359 (task_number=545)
**Deadline**: 2026-05-26 (alpha 5/31 上线前可访问)
**Estimated**: 8h (AI 辅助)
**Owner**: 邓晖
**Status**: 设计阶段（PR phase 1，待批准后进开发 phase 2）

---

## 1. 目标 + 受众

### 1.1 目标
- alpha 5/31 上线时官网可访问，**新用户能完成注册引流**到 MOII（C 端）
- 落地页讲清楚 MOII 是什么、能做什么、为什么用它
- 部署到 EdgeOne 自定义域名（如 `moii.app` / `tryminmoii.com`，运营定）

### 1.2 受众（按访问优先级）
1. **D2C 直访用户** — 听播客 / 朋友推荐 / 媒体看到，第一次接触 MOII
2. **媒体 / 投资人** — 看产品定位 + 团队背景 + 试用入口
3. **存量 MOII C 端用户** — 找登录 / 充值 / 帮助入口

### 1.3 非目标
- ❌ 商家后台（已有 bot8p-store-admin）
- ❌ 实体桌宠购买（脱钩到独立电商页面）
- ❌ 完整 docs / 开发者文档（5/31 后再说）

---

## 2. 信息架构（IA）

```
moii-user-web/
├── 落地页 /              ← hero + features + CTA "立即体验"
├── 产品介绍 /about       ← MOII 是什么 / 适合谁 / 4 大场景
└── 登录 /login           ← supabase auth (email + magic link)
    └── 注册流引导 → 自动重定向到 MOII chat 入口
```

> **2026-05-21 调整**：砍掉 `/pricing`（task AC-1 原列了 4 路由，按 owner 决策 alpha 阶段不展示定价 — 留到正式版再加）。

### 2.1 跳转关系图

```
       ┌─────────────────────────┐
       │  / (Landing)            │
       │  CTA: 立即体验           │
       └──┬──────────────┬───────┘
          │              │
   ┌──────▼─────┐        │
   │ /about     │        │
   │ 4 大场景    │        │
   └──────┬─────┘        │
          │   CTA: 立即试用 │
          ▼              ▼
       ┌─────────────────────────┐
       │ /login                  │
       │ supabase email magic    │
       └──┬──────────────────────┘
          │  注册成功
          ▼
       ┌─────────────────────────┐
       │ MOII chat (外链)         │
       │ chat.moii.app           │
       └─────────────────────────┘
```

---

## 3. 路由表 + 内容契约

| 路由 | 文件 | 主要 section | CTA | SEO 重点 |
|---|---|---|---|---|
| `/` | `app/page.tsx` | Hero + 4 Feature Cards + Testimonials + Footer CTA | "立即体验" → /login | "MOII 网吧 AI 助手 / 智能小墨" |
| `/about` | `app/about/page.tsx` | 产品故事 + 4 场景 + 团队简介 + FAQ | "立即试用" → /login | "MOII 团队 / 网吧场景 AI" |
| `/login` | `app/login/page.tsx` | supabase magic link 表单 + 隐私 / 服务条款链接 | "发送登录链接" | noindex（auth 页面） |

> FAQ 从原 `/pricing` 页迁到 `/about` 页底部（"怎么开始 / 数据隐私 / 跨设备同步"等通用问答，不含定价相关）。

---

## 4. Wireframe（ASCII）

### 4.1 落地页 `/`

```
┌─────────────────────────────────────────────────────┐
│ [Logo MOII]              [关于] [定价] [登录]         │
├─────────────────────────────────────────────────────┤
│                                                     │
│         MOII — 你的网吧 AI 小伙伴                     │
│      记得你爱玩 LOL，记得你喝可乐不要冰                │
│                                                     │
│           [立即体验 →]   [了解更多]                    │
│                                                     │
│         (Hero image / 截图 chat 界面)                 │
├─────────────────────────────────────────────────────┤
│              MOII 能做什么                            │
│                                                     │
│  ┌─────────┐ ┌─────────┐ ┌─────────┐ ┌─────────┐  │
│  │ 🎮 游戏  │ │ 🍔 点餐  │ │ 💳 充值  │ │ 🔧 报障  │  │
│  │ 推荐     │ │ 下单     │ │ 查询     │ │ 处理     │  │
│  └─────────┘ └─────────┘ └─────────┘ └─────────┘  │
├─────────────────────────────────────────────────────┤
│              用户怎么说（占位 3 条引言）              │
├─────────────────────────────────────────────────────┤
│              准备好了？                              │
│         [立即体验 →]                                  │
├─────────────────────────────────────────────────────┤
│  Footer: 产品 | 关于 | 联系 | © 2026 MOII           │
└─────────────────────────────────────────────────────┘
```

### 4.2 about 页 `/about`

```
┌─────────────────────────────────────────────────────┐
│ [Nav]                                               │
├─────────────────────────────────────────────────────┤
│         为什么做 MOII?                                │
│         (200 字产品故事 — 网吧场景痛点 / AI 方案)      │
├─────────────────────────────────────────────────────┤
│             4 大场景详解                             │
│  ┌──────────────────────────────────────────────┐  │
│  │ 1. 游戏推荐 — 记得你的口味 (截图)             │  │
│  │ 2. 点餐下单 — 一句话搞定 (截图)               │  │
│  │ 3. 余额查询 — 主动提醒 (截图)                 │  │
│  │ 4. 设备报障 — 不用走前台 (截图)               │  │
│  └──────────────────────────────────────────────┘  │
├─────────────────────────────────────────────────────┤
│         团队（占位：邓晖 / 陈洪印 / 唐超 / 其他）      │
├─────────────────────────────────────────────────────┤
│              常见问题（4 条 FAQ）                    │
│  - 怎么开始？    - 数据隐私？                        │
│  - 跨设备同步？  - 没接入 MOII 的网吧能用吗？         │
├─────────────────────────────────────────────────────┤
│         [立即试用 →]                                  │
└─────────────────────────────────────────────────────┘
```

### 4.3 login 页 `/login`

```
┌─────────────────────────────────────────────────────┐
│ [Nav]                                               │
├─────────────────────────────────────────────────────┤
│                                                     │
│            欢迎回到 MOII                             │
│                                                     │
│         ┌──────────────────────────┐                │
│         │ 邮箱地址                  │                │
│         │ ┌──────────────────────┐ │                │
│         │ │ name@example.com     │ │                │
│         │ └──────────────────────┘ │                │
│         │  [发送登录链接 →]         │                │
│         │                          │                │
│         │  我们会发一封邮件          │                │
│         │  点击链接即可登录          │                │
│         └──────────────────────────┘                │
│                                                     │
│        登录即同意 [服务条款] 和 [隐私政策]            │
└─────────────────────────────────────────────────────┘
```

---

## 5. 视觉风格

### 5.1 颜色（与 MOII 品牌呼应）

| 用途 | 色值 | 备注 |
|---|---|---|
| 主色 (primary) | `#5B5BD6` | 紫蓝色 — MOII 品牌色（待运营确认） |
| 强调 (accent) | `#FF6B6B` | 暖红 — CTA 按钮 |
| 背景 (bg) | `#FAFAFA` (light) / `#0F0F12` (dark) | 浅 / 深主题 |
| 文字 (text) | `#1A1A1A` / `#F5F5F5` | 高对比 |
| 边框 (border) | `#E5E5E5` / `#27272A` | |
| 成功 / 错误 | `#10B981` / `#EF4444` | 标准 |

### 5.2 字体

- **中文**: 系统默认（PingFang SC / Microsoft YaHei fallback）
- **英文**: Inter (Google Fonts) — 现代易读
- **代码块**: JetBrains Mono（不用于官网，预留 docs）

### 5.3 间距 tokens（Tailwind 标准）

- `space-1` = 4px / `space-4` = 16px / `space-8` = 32px / `space-16` = 64px
- 容器最大宽 `max-w-7xl` (1280px)，文字内容 `max-w-2xl` (672px)

### 5.4 圆角 + 阴影

- 卡片圆角: `rounded-xl` (12px)
- 按钮圆角: `rounded-lg` (8px)
- 阴影: `shadow-sm` (落地) / `shadow-lg` (浮起的卡片 hover)

---

## 6. 组件清单

复用度高的 reusable component（建在 `components/` 下）：

| 组件 | 用途 | 出现页面 |
|---|---|---|
| `<Header>` | 顶部导航 | 所有页 |
| `<Footer>` | 底部 | 所有页 |
| `<Hero>` | 大标题 + sub + CTA | / |
| `<FeatureCard>` | icon + title + desc | / + /about |
| `<FAQItem>` | accordion 问答 | /about |
| `<TestimonialCard>` | 用户引言 | / |
| `<Button>` | 主 / 次按钮 | 所有页 |
| `<MagicLinkForm>` | supabase auth 表单 | /login |

---

## 7. 内容文案草稿（占位）

### 7.1 落地页 Hero
- **H1**: MOII — 你的网吧 AI 小伙伴
- **Sub**: 记得你爱玩 LOL，记得你喝可乐不要冰。在每家接入 MOII 的网吧，都有一个懂你的小墨。
- **CTA**: 立即体验

### 7.2 4 Feature Cards
| 场景 | Title | Desc |
|---|---|---|
| 🎮 游戏 | 游戏推荐 | 根据你最近玩过的、想试的、朋友在玩的，给你最匹配的游戏 |
| 🍔 点餐 | 食物点单 | "来份炒饭"就行，小墨知道你不要香菜 |
| 💳 充值 | 余额查询 | 实时余额 + 主动提醒，不会突然没钱中断游戏 |
| 🔧 报障 | 设备报障 | 鼠标坏了？跟小墨说，前台立刻收到通知 |

### 7.3 About 页 FAQ 文案（占位）
- **怎么开始？** 找接入了 MOII 的网吧 / 桌宠，告诉小墨你的偏好，剩下交给它。
- **数据隐私？** 你的对话和偏好只用来让小墨更懂你，不卖给第三方；详见隐私政策。
- **跨设备同步？** 用同一邮箱注册的账号在不同网吧 / 桌宠上小墨都认你（alpha 期跨设备记忆 6 月底完整上线）。
- **没接入 MOII 的网吧能用吗？** 暂时不行，alpha 期跟特定合作网吧绑定，普通用户可来体验店。

---

## 8. 技术栈决策

| 维度 | 选择 | 理由 |
|---|---|---|
| 框架 | Next.js 14 App Router | SSR for SEO，落地页对 SEO 敏感；App Router 是 14+ 主推 |
| 语言 | TypeScript | 团队习惯，类型安全 |
| 样式 | Tailwind CSS | 快速原型，不需要复杂主题；mvp 阶段最快 |
| UI 库 | shadcn/ui（按需 copy 组件）| 无 npm dep，组件源码进项目方便改；优秀 a11y |
| 字体 | Inter via `next/font` | Next.js 内置优化 |
| Auth | supabase-js + magic link | 跟后端 (langgraph-server) supabase 共用 |
| 部署 | **EdgeOne (腾讯云)** | task AC 指定；中国大陆 CDN 加速 |
| 域名 | 待定 (运营) | 5/26 dl 前需要确定域名 |
| 包管理 | pnpm | 比 npm 快，monorepo 友好 |

### 8.1 不用什么 + 理由

- ❌ Redux / Zustand — 官网无复杂状态，React Context + 本地 state 够
- ❌ tRPC / GraphQL — 静态官网无 API 层，pricing 数据写死 JSON
- ❌ CMS (Sanity / Contentful) — alpha 期文案直接放代码里，节省集成时间
- ❌ Analytics 平台（暂缓）— 5/31 后再接 PostHog / Mixpanel

---

## 9. 部署架构

```
GitHub (Michael00911/moii-mvp)
    │  push to main (moii-user-web/**)
    ▼
EdgeOne Pages
    │  next build → 静态 + SSR routes
    ▼
[CDN 边缘节点 — 中国大陆 + 香港]
    │
    ▼
用户访问 moii.app / xxxx
    │
    ├─ /, /about, /pricing → 静态预渲染（CDN cache）
    └─ /login → SSR + 调 supabase auth (https://peimmclwkgoxoxbhqrud.supabase.co)
```

### 9.1 EdgeOne 配置（部署文档单独 EdgeOne setup 步骤）

- **Build command**: `pnpm install && pnpm build`
- **Output dir**: `.next`
- **Node version**: 20
- **Env vars**: `NEXT_PUBLIC_SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_ANON_KEY`（PR phase 2 加）

---

## 10. 实施计划（开发阶段，phase 2）

### 10.1 Step 1: 骨架 (1h)
- `moii-user-web/` 子目录
- `pnpm create next-app` Next.js 14 + TS + Tailwind + App Router
- `.gitignore` / `package.json` / `next.config.js` / `tsconfig.json`
- 顶层 README

### 10.2 Step 2: 3 路由 (1.5h)
- `app/page.tsx` 落地页
- `app/about/page.tsx`
- `app/login/page.tsx`（仅静态 — auth 留 Step 4）

### 10.3 Step 3: 复用组件 (2h)
- `components/Header.tsx` / `Footer.tsx` / `Hero.tsx` / `Button.tsx`
- `components/FeatureCard.tsx` / `FAQItem.tsx` / `TestimonialCard.tsx`
- Tailwind config (`tailwind.config.ts`) 锁定 colors + spacing tokens

### 10.4 Step 4: supabase auth (1.5h)
- `lib/supabase.ts` client
- `components/MagicLinkForm.tsx`
- `app/auth/callback/route.ts` 接 magic link 回调
- redirect 到 chat.moii.app（环境变量）

### 10.5 Step 5: EdgeOne 部署 (1h)
- 推 main 后跑 EdgeOne build
- 配自定义域名 + HTTPS（Let's Encrypt 自动）
- 验证 4 路由全部可访问 + login 注册流通

### 10.6 Step 6: 单测 + a11y check (0.5h)
- vitest 跑 component 基础渲染测试
- `pnpm dlx pa11y http://localhost:3000` 4 个页面 a11y check

**总: 7.5h**（砍 /pricing 省 0.5h）

---

## 11. 验收（AC）映射

| AC | 实施步骤 | 验证 | 备注 |
|---|---|---|---|
| AC-1 仓库初始化 + Next.js 骨架 + 路由 | Step 1 + 2 | `pnpm dev` 访问 3 路由都不 404 | task 原 AC 含 `/pricing`，**已与 owner 确认砍掉**（rd task 描述同步更新） |
| AC-2 落地页 hero + features + CTA | Step 3 | `/` 渲染 Hero + 4 FeatureCard + CTA 按钮跳 /login | — |
| AC-3 EdgeOne 部署 + 自定义域名 | Step 5 | 公网 https://<域名>/ 200 + 3 路由都能访问 | — |
| AC-4 supabase auth 注册流可用 | Step 4 | /login 输邮箱 → 收到邮件 → 点链接 → 登录成功 redirect | — |

---

## 12. 风险 + 缓解

| 风险 | 缓解 |
|---|---|
| 5/26 dl 紧 + 设计 / 开发 / 部署一人扛 | AI 辅助 + 复用 shadcn/ui，组件不从零写 |
| 域名 + EdgeOne 账号在运营手上，可能卡部署 | Step 1-4 提前做，部署 Step 5 等运营 ready；本地 + Vercel preview 先验证 |
| supabase magic link 中国大陆邮件送达问题 | 备选方案：手机验证码（supabase phone auth），但 alpha 期先用 email + 测试时用 gmail/outlook |
| 设计风格跟 MOII chat 端不一致 | 本设计文档锁定 colors / fonts / spacing tokens，chat 端 follow |
| 落地页文案需要运营 review | DESIGN.md 列了占位文案，开发完后 PR 时 @ 运营 review 替换 |

---

## 13. 待定（运营 + Owner 决策）

- [ ] **域名**：moii.app / tryminmoii.com / 其他 — 由运营定
- [ ] **品牌主色**: `#5B5BD6` 紫蓝 — 提案，待运营确认
- [ ] **MOII chat 入口 URL**: `chat.moii.app` ? 或现有 `langgraph-server` 公网地址
- [ ] **团队页内容**: 真名 / 化名 / 是否放头像
- [ ] **Logo**: 当前用文字 LOGO "MOII"，是否做图形 mark
- [ ] **rd task AC 同步**：task#545 AC-1 原列了 `/pricing`，需 PATCH 更新（已确认砍掉）

---

## 14. Phase 2 开发 PR 计划

设计文档通过后，开发阶段拆为：

- **Phase 2a** (~+600 行)：骨架 + 3 路由静态 + Tailwind 配置 + Header/Footer/Button 组件
- **Phase 2b** (~+700 行)：Hero / FeatureCard / FAQItem / TestimonialCard 完整组件 + 3 页内容填充
- **Phase 2c** (~+500 行)：supabase auth + login 表单 + redirect 流程
- **Phase 2d** (~+200 行)：EdgeOne 部署配置 + 自定义域名验证 + a11y 测试

总：~2000 行（砍 /pricing 后 -200）— 落在 [1000, 1500] 上限以上，**拆 2-3 个 PR**：
- 推荐拆法：Phase 2a + 2b 合并为 PR-A (~1300 行 = 合规)，Phase 2c + 2d 合并为 PR-B (~700 行 = bug fix 类接受 void)

---

## 15. 参考

- 架构上下文：本仓库 langgraph-server 是 MOII C 端后端，moii-user-web 是注册引流前端，两者**独立部署**通过 supabase auth 共享用户身份
- shadcn/ui: https://ui.shadcn.com
- Next.js 14 App Router: https://nextjs.org/docs/app
- supabase magic link: https://supabase.com/docs/guides/auth/auth-magic-link
- EdgeOne Pages: https://edgeone.cloud.tencent.com/pages
