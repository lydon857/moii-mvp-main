# ⚠️ DEPRECATED — 店长后台页面已废弃

**状态**：不再维护、不要新加页面、不要绑新 API。
**标记时间**：2026-04-21

## 为什么废弃

**店长端形态重新定调**（2026-04-21）：
> 店长端 = **智能 Agent**，能改店铺设置 + 查营收报表。
> **不做** CRUD 后台管理页面。

本目录 7 个页面（dashboard / conversations / devices / guide / knowledge / menu / settings）原本是传统管理后台的方向，已不再符合产品方向。

## 替代路径

| 能力 | 原方式 | 新方式 |
|---|---|---|
| 看营收 / 上座率 | `shop/dashboard.tsx` 卡片渲染 | 店长对话："今日营收多少" → bot8p 返回数据卡片 |
| 改店铺设置 | `shop/settings.tsx` 表单 | 店长对话："把 A 区价格改 20" → bot8p 二次确认 |
| 看设备状态 | `shop/devices.tsx` 列表 | 店长对话："哪些机器故障" → bot8p 返回 |
| 看对话记录 | `shop/conversations.tsx` | 下沉到平台侧 `/logs`，店长不需要 |
| 菜单 / 知识库 | `shop/menu.tsx` / `knowledge.tsx` | 平台侧统一下发，店长不在 UI 里改 |

## 新入口形态

- **Web 对话界面**（类 ChatGPT）+ Agent 返回结构化数据时渲染为卡片
- 位置：新增 `admin/src/pages/bot8p/` 或独立前端（Phase 3 决定）
- 本目录 `shop/` 仅保留参考，不再路由、不再维护

## 相关清理（Phase 3 启动时）

- `admin/src/App.tsx` 移除 Shop Routes
- 删除 `admin/src/components/layout/shop-layout.tsx`
- 删除 `admin/src/components/chat/ai-chat-panel.tsx`（曾指向 deprecated agent-shopkeeper:8005）
- `admin/src/lib/mock-data.ts` 精简为仅 platform 侧使用的 mock
