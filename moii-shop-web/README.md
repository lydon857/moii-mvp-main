# bot8p-frontend · 八哥店长工作台

> 网吧店长端 AI 助手"八哥"的 Web 前端。
> 后端：[`langgraph-server/apps/bot8p`](../langgraph-server/apps/bot8p)（FastAPI + LangGraph）
> 上游：店长端 API（`MENU_API_URL`），13 个接口

## 一、项目概览

### 技术栈

| 类目 | 选型 |
|---|---|
| 工具链 | Vite 6 + React 19 + TypeScript |
| 样式 | Tailwind v4（OKLCH design token） |
| 状态 | Zustand（持久化 token / session_id / mock 开关） |
| 流式 | Fetch + ReadableStream（不依赖 EventSource，可带 Authorization） |
| 图标 | lucide-react |
| 字体 | 思源宋体（标题）+ JetBrains Mono（数字）+ 系统中文黑体 |

### 体积预算

| 资源 | 大小 |
|---|---|
| `dist/index.html` | 0.6 KB |
| `dist/assets/index-*.css` | 13 KB（gzip 3 KB） |
| `dist/assets/index-*.js` | 254 KB（**gzip 78.6 KB**） |

低于 web 性能预算的 landing 上限（150 KB gzipped）。

### 视觉方向

"店长工作台 · 编辑级"——反 SaaS 模板：

- 暗墨底 + 米白文字 + 八哥琥珀点缀色
- 直角形状，几乎不用圆角
- 文档式分段（不是气泡），左侧 ruler 标记
- 工具调用 inline 小票流：`→ manager.shift · 286ms · ✓`
- Fast Path 命中显示琥珀印章 + stamp 动画
- 等宽数字撑住"网吧 dashboard"的密度

---

## 二、运行（三种方式）

### A. Docker Compose（推荐，与仓库其他服务一致）

仓库根目录已在 `docker-compose.yaml` 中加了 `bot8p-frontend` 服务（紧邻 `langgraph-bot8p`）。

```bash
# 在仓库根
cd /path/to/moii-mvp

# 单独构建 + 起前端（依赖会自动起）
docker compose up -d --build bot8p-frontend

# 全栈
docker compose up -d
```

启动后访问：

- **前端**：<http://localhost:5180>
- **健康检查**：<http://localhost:5180/health>
- **后端 API（经 nginx 反代）**：<http://localhost:5180/api/...>
- **后端 API（直连）**：<http://localhost:8200/api/...>

容器规格：

| 项 | 值 |
|---|---|
| 容器名 | `moii-bot8p-frontend` |
| 镜像 tag | `${ACR_REGISTRY:-moii}/bot8p-frontend:${IMAGE_TAG:-latest}` |
| 暴露端口 | `${BOT8P_FRONTEND_PORT:-5180}:80` |
| 网络 | `default`（与 `langgraph-bot8p` 互通） |
| 依赖 | `langgraph-bot8p` |

### B. 本地开发（Vite dev server）

```bash
cd bot8p_frontend
npm install         # Node 20.19+ 或 22.12+
npm run dev         # 起在 http://localhost:5180
```

`vite.config.ts` 内置 dev proxy：`/api/* → http://localhost:8200`，需要后端 `langgraph-bot8p` 在宿主 8200 端口跑（直接 `docker compose up -d langgraph-bot8p` 即可）。

### C. 独立部署（仅前端）

```bash
cd bot8p_frontend

# 生产构建
npm run build       # 输出到 dist/

# 自托管：把 dist/ 丢给任意静态服务器
# nginx 模板见 ./nginx.conf（已配 SSE 反代）

# 或手工构建镜像
docker build -t bot8p-frontend:local .
docker run -d \
  --name bot8p-frontend \
  --network <your_compose_network> \
  -p 5180:80 \
  bot8p-frontend:local
```

> ⚠️ 独立 `docker run` 时如果用默认 bridge 网络，nginx 会因为找不到 `langgraph-bot8p` 主机而启动失败。**必须把容器加入和后端同一个 docker network**。

---

## 三、配置

### 环境变量（compose 注入）

| 变量 | 默认 | 说明 |
|---|---|---|
| `BOT8P_FRONTEND_PORT` | `5180` | 宿主端口 |
| `ACR_REGISTRY` | `moii` | 镜像 registry 前缀 |
| `IMAGE_TAG` | `latest` | 镜像 tag |

后端 baseUrl、token、user_id、mock 开关存在浏览器 `localStorage` 的 `bot8p:config` key 下，**不是构建时常量**。默认值：

| 字段 | 默认 | 说明 |
|---|---|---|
| `baseUrl` | `""`（走 nginx 同源 `/api`） | 反代到 `langgraph-bot8p:8200` |
| `token` | `testbot8p` | 后端 `BOT8P_API_TOKEN` |
| `userId` | `manager_1` | 落审计 `operator_id` |
| `useMock` | `false` | 切到内置 mock 数据（按真实 schema） |

切换 Live ↔ Mock：右上角徽章按钮。

### nginx 反代关键点

`nginx.conf` 处理三件事：

1. **SPA 路由 fallback**：`try_files $uri $uri/ /index.html`
2. **静态资源缓存**：`*.js / *.css / *.woff2 ...` → 7 天 immutable
3. **SSE 代理**（关键）：

```nginx
location /api/ {
  proxy_pass http://langgraph-bot8p:8200/api/;
  proxy_buffering off;        # ← SSE 关键：关 buffering 否则 token 会被攒批
  proxy_cache off;
  proxy_request_buffering off;
  chunked_transfer_encoding on;
  proxy_read_timeout 600s;
}
```

如果换其他反向代理（caddy / traefik / 云 LB），同样的 SSE 配置要确保有。

---

## 四、目录结构

```
bot8p_frontend/
├── Dockerfile                 # 多阶段：Node 20 builder + nginx alpine runtime
├── nginx.conf                 # 静态托管 + /api SSE 反代
├── .dockerignore
├── package.json               # npm（与仓库其他前端一致）
├── tsconfig.json              # ref tsconfig.app.json + tsconfig.node.json
├── vite.config.ts             # alias @ → src，dev proxy
├── index.html                 # 入口 + Google Fonts preconnect
├── prototype/                 # 旧版 CDN-React 原型（11 文件，归档保留）
└── src/
    ├── main.tsx
    ├── App.tsx                # 三段式布局：Sidebar | (Header + Stream + Quick + Input)
    ├── styles/
    │   ├── tokens.css         # OKLCH 色板 / 字体 / 间距 / 形状 / 动效 token
    │   └── global.css         # Tailwind v4 @theme + 关键帧 + 滚动条
    ├── types/
    │   └── api.ts             # 严格对齐上游店长端 API.md 真实 schema
    ├── store/
    │   └── chat.ts            # Zustand：useChat / useConfig（持久化）
    ├── lib/
    │   ├── sse.ts             # ReadableStream SSE 客户端
    │   ├── mockStream.ts      # 离线 mock（按真实 schema 构造，网吧业务）
    │   ├── intentMap.ts       # Intent / Tool 中文标签
    │   └── utils.ts           # cn / splitYuan / formatDuration / shortId
    └── components/
        ├── brand/Mark.tsx     # 几何派八哥 SVG（菱形 + 三角喙 + 琥珀眼）
        ├── layout/
        │   ├── Sidebar.tsx
        │   └── Header.tsx
        ├── chat/
        │   ├── MessageBubble.tsx   # 文档式分段 + 小票流 + Fast Path 印章
        │   ├── Stanza.tsx          # 段落正文（流式光标）
        │   ├── InputArea.tsx
        │   └── QuickPhrases.tsx
        └── widgets/
            ├── _primitives.tsx     # Panel / HeroStat / Stat / ProgressRow / DataTable
            ├── ShiftWidget.tsx
            ├── OverviewWidget.tsx
            ├── RevenueWidget.tsx
            ├── MemberLevelsWidget.tsx
            ├── RechargeRankWidget.tsx
            ├── OrderListWidget.tsx
            ├── InventoryWidget.tsx     # GoodsCategories / GoodsList / GoodsStock 三件
            ├── KnowledgeWidget.tsx
            └── index.tsx              # 分发器 + 信封脱壳（兼容 fast_path / graph）
```

---

## 五、后端协议依赖

本前端依赖 **bot8p 后端 SSE 事件 `tool_call_result` 携带 `data` 字段**。

### 协议升级（已在仓库当前 main.py 上完成）

`langgraph-server/apps/bot8p/main.py` 改了两处：

```python
# fast_path 路径（L335-348）
yield _sse_event("tool_call_result", {
    "tool": fast_hit.tool_name,
    "success": True,
    "data": _fast_data,         # ← 新增
})

# graph 路径（L405-422）
yield _sse_event("tool_call_result", {
    "tool": tool,
    "success": ...,
    "error": ...,
    "data": _payload,           # ← 新增
})
```

`bot8p-api.md §5 event: tool_call_result` 表新增了 `data` 字段说明。
`tests/test_bot8p_main.py::TestApiChatStream` 两条 SSE 测试已加 `'"data"' in text` 断言。

### 信封兼容

fast_path 与 graph 两条路径剥信封的层数不同：

- **graph 路径**：`tool_call_result.data` = 业务对象（已剥一层）
- **fast_path 路径**：`tool_call_result.data` = `{code, msg, data: 业务对象}`（多一层）

前端 `src/components/widgets/index.tsx` 的 `unwrap()` 函数自动检测 `{code, data}` 信封并往里钻一层，**两条路径下 widget 都能拿到正确的业务对象**，无需后端再调整。

---

## 六、Intent ↔ Widget 映射

| Intent | 触发工具 | 渲染 widget |
|---|---|---|
| `shift_report` | `manager.shift` | ShiftWidget（settlement / income / channel 三段） |
| `revenue_query` | `manager.revenue` / `manager.overview` | RevenueWidget / OverviewWidget |
| `member_query` | `manager.member_levels` / `manager.recharge_rank` | MemberLevelsWidget / RechargeRankWidget |
| `order_query` | `order.list` / `order.detail` | OrderListWidget |
| `inventory_query` | `goods.categories` / `goods.list` / `goods.stock` | InventoryWidget 系列 |
| `insight_query` | 多 manager.* 组合 | 触发的 widget 串联 |
| `knowledge` | `knowledge.retrieve` | KnowledgeWidget |
| `chitchat` / `greeting` / `clarify` / `security_denial` / `out_of_scope` | — | 仅文本，不渲染 widget |

---

## 七、常见问题

### 1. 启动后没看到任何 widget，只有文字回复

后端 `tool_call_result` 没带 `data` 字段。检查：

```bash
curl -N -H "Authorization: Bearer testbot8p" \
  -H "Content-Type: application/json" \
  -d '{"query":"交班","user_id":"manager_1"}' \
  http://localhost:5180/api/chat/stream | head -10
```

应能看到 `event: tool_call_result` 那一行 `data:` payload 中**含 `"data": {...}`**。如果没有：

```bash
# 重新构建后端镜像让代码改动生效
docker compose build langgraph-bot8p
docker compose up -d --force-recreate --no-deps langgraph-bot8p
```

### 2. 前端 token 流是攒批一次性出现，不是逐字打字

nginx 反代少了 SSE 配置。确认 `nginx.conf` 中 `/api/` location 含：

```nginx
proxy_buffering off;
proxy_cache off;
proxy_request_buffering off;
chunked_transfer_encoding on;
```

### 3. nginx 启动报 `host not found in upstream "langgraph-bot8p"`

容器没在 docker compose 的 `default` 网络里。**用 `docker compose up bot8p-frontend` 启动，不要用 `docker run`**；如确实要独立 `docker run`，加 `--network moii-mvp_default`（compose 默认网络名）。

### 4. 401 Unauthorized

前端 localStorage 里的 `bot8p:config.token` 与后端 `BOT8P_API_TOKEN` 不一致。

- 默认 token：`testbot8p`
- 修改：在浏览器 console 执行：

```js
const cfg = JSON.parse(localStorage.getItem('bot8p:config'))
cfg.state.token = 'your_real_token'
localStorage.setItem('bot8p:config', JSON.stringify(cfg))
location.reload()
```

### 5. 想看更丰满的演示数据（无网吧真实数据时）

右上角点 **LIVE → MOCK** 切换。`src/lib/mockStream.ts` 内置一套按上游 schema 构造的网吧 mock 数据：

- 黑金电竞区、钻石包间、休闲卡座、主播专区、青春区共 5 区
- 8 位充值会员 + 5 档会员等级（普通 / 银卡 / 金卡 / 钻石 / 黑金）
- 6 类商品分类 + 真实订单流水 6 单

### 6. 想加新的 intent / 新 widget

1. `src/types/api.ts` 加上游 data schema
2. `src/components/widgets/` 加 widget 组件
3. `src/components/widgets/index.tsx` 在分发器里加 `callData(msg, 'tool.name')` 分支
4. （可选）`src/lib/mockStream.ts` 加对应 mock 数据
5. （可选）`src/components/chat/QuickPhrases.tsx` 加快捷短语

---

## 八、与 prototype 的差异（旧 → 新）

旧版 `prototype/` 保留作参考，新版差异：

| 维度 | prototype | 新版 |
|---|---|---|
| 工程化 | CDN React + Babel + Tailwind CDN | Vite 6 + TS + Tailwind v4 build |
| 视觉 | 默认 SaaS 蓝 + 圆角气泡 + Bot 头像 | 暗墨 + 琥珀点缀 + 文档式分段 + 几何 logo |
| 数据 | widget 全 hardcode mock | 通过 SSE 拿真上游 data |
| widget 数量 | 3 种（summary / chart / config） | 9 种覆盖 7 个 intent |
| 协议 bug | `tool_call_result.data` 后端不传 | 协议已升级 + 测试 + 文档更新 |
| 字体 | 系统默认 | 思源宋体 + JetBrains Mono |
| 包大小 | 运行时拉 ~3 MB CDN | 78.6 KB gzipped |

---

## 九、E2E 测试

用 **Playwright** 跑端到端测试，覆盖全部 22 条常用语 + Live 链路 smoke。

### 测试矩阵

| 套件 | 用例数 | 模式 | 说明 |
|---|---|---|---|
| `tests/e2e/quick-phrases.spec.ts` | 22 | Mock | 7 个分组下所有常用语，每条断言：用户消息 → 助手段落 → 工具调用小票 → Fast Path 印章（如适用） → Widget 渲染 → intent 标签 |
| `tests/e2e/live-smoke.spec.ts` | 2 | Live | 真链路 smoke：前端 → nginx → langgraph-bot8p → 上游 API |

### 跑测试

前置条件：`bot8p-frontend` 容器（5180）和 `langgraph-bot8p` 容器（8200）都在跑。

```bash
cd bot8p_frontend

# 全量（22 mock + 2 live smoke）
npm run test:e2e

# 只跑 mock（CI 友好，不依赖后端 LLM）
npx playwright test --grep-invert @smoke

# 只跑 Live smoke
npm run test:e2e:smoke

# 交互式 UI 模式（边调试边看）
npm run test:e2e:ui

# 看上次报告
npm run test:e2e:report
```

### 测试契约

`tests/e2e/helpers/chatPage.ts::ALL_PHRASES` 是 23 条常用语的"数据契约表"：

```typescript
{ group: '当班', phrase: '当班汇总', intent: 'shift_report', fastPath: true,
  tools: ['manager.shift'], widgetMarkers: ['当班汇总', '收入构成', '支付渠道'] }
```

新增 quick phrase 时需要：
1. 在 `src/components/chat/QuickPhrases.tsx` 加显示
2. 在 `src/lib/mockStream.ts::pickMock` 加关键词分支
3. 在 `tests/e2e/helpers/chatPage.ts::ALL_PHRASES` 加期望契约

三者保持同步，E2E 套件就是回归网。

### 实测耗时

| 套件 | 用例数 | 耗时 |
|---|---|---|
| Mock 全量 | 22 | ~1.3 min |
| Live smoke | 2 | ~5 s |
| **总计** | **24** | **~1.4 min** |

Mock 模式覆盖前端的"7 种 widget × 全部常用语"组合，Live smoke 验证后端真链路打通。两层加起来既快又稳。

### 常见问题

| 现象 | 原因 / 修复 |
|---|---|
| `expect(last.locator('.caret')).toHaveCount(0)` 超时 | SSE 流没结束，可能后端 LLM 慢或 nginx 没关 buffering（见 §3） |
| Live smoke 失败但 mock 全过 | 后端 fast_paths.json 关键词与前端 mock 不一致——后端配置问题，不是前端 bug |
| `host not found in upstream` | bot8p-frontend 容器没在 docker compose 默认网络里（用 `docker compose up`，不用 `docker run`） |

---

## 十、相关文档

- 后端 API：[`langgraph-server/docs/bot8p-api.md`](../langgraph-server/docs/bot8p-api.md)
- 上游 API：[`langgraph-server/docs/店长端 API.md`](../langgraph-server/docs/店长端%20API.md)
- 后端实现：[`langgraph-server/apps/bot8p/main.py`](../langgraph-server/apps/bot8p/main.py)
- 仓库总编排：[`docker-compose.yaml`](../docker-compose.yaml)
