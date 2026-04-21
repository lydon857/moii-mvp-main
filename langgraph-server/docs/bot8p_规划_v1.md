# 8P 店长端（bot8p）MVP 规划 v1

> 定稿日期：2026-04-21
> 范围：仅规划，暂不实现
> 参考决策：memory `project_shopkeeper_scope.md` + 2026-04-21 决策

---

## 1. 定位与边界

### 1.1 产品定位
店长端 = **纯 AI Agent**，面向店长（非顾客），解决两类诉求：
- **查**：经营数据报表（营收/班次/上座/会员/充值排行）
- **改**：店内配置（价格/时段/会员政策/区域等） — MVP 阶段写 API 未就绪，仅规划

长远扩展到：经营 skill 库 + 动态规划 + 营销手段（L2-L5，本文档不展开）。

### 1.2 不做什么
- 不做传统 CRUD 管理后台（`admin/src/pages/shop/` 已 DEPRECATED）
- 不复用 `agent-shopkeeper/` 旧独立仓（Ollama tool-calling 版，已 DEPRECATED）
- 不替代顾客端 moii（两边人设、场景、交互形态完全不同）

### 1.3 人设
- 名称：八哥
- 视角：店长助理，像一个熟悉业务的店员
- 语气：汇报式 + 可追问，数字精确、结论先行
- 不用口语化昵称（区别于 moii 的"小八"桌宠人设）

---

## 2. 架构总览

### 2.1 在整个系统里的位置

```
 ┌──────────────────┐        ┌─────────────────┐
 │  店长（入口三选）│        │ 顾客（moii）    │
 │  - HTTP 单轮     │        │ - 桌宠/语音     │
 │  - SSE 流式      │        │ - QQ（暂缓）    │
 │  - 后台嵌入      │        └────────┬────────┘
 └────────┬─────────┘                 │
          │                           │
          ▼                           ▼
 ┌──────────────────┐        ┌─────────────────┐
 │  langgraph-bot8p │        │  moii(8100)     │
 │  apps/bot8p/     │        │  apps/moii/     │
 │   :8200          │        └────────┬────────┘
 └────────┬─────────┘                 │
          │      复用 engine/         │
          │      复用 upstream_auth   │
          ▼                           ▼
 ┌────────────────────────────────────────────┐
 │  商品/订单/店长端 API（同一服务，独立部署）│
 │  认证：test-encrypt + login → token       │
 │  13 接口：商品 3 + 订单 4 + 店长 6         │
 └────────────────────────────────────────────┘
```

### 2.2 与 moii 的共享边界

| 共享 | 复用 | 说明 |
|---|---|---|
| `engine/` | ✅ 完整复用 | graph/router/skill_loader/tool_registry/intent_cache/decision_engine 全部 app-agnostic |
| `apps/moii/tools/upstream_auth.py` | ✅ 直接 import | login + token 缓存 + 响应解密已就绪 |
| `apps/moii/tools/http_helper.py` | ✅ 直接 import | `request_upstream(path, method, body)` 封装 |
| `core/` | ✅ 直接 import | config/db_pool/request_id/version |
| `memory/` | ⚠️ 可选 | 店长端是否需要跨会话记忆（如"上次提到的价格调整"）待定 |
| `apps/moii/skills/*` | ❌ 不复用 | 人设、场景完全不同，全部另写 |
| `apps/moii/tools/billing|food|fault|...` | ❌ 不复用 | 面向顾客的工具，店长端需要独立一套 |

**原则**：把 app-agnostic 的基础能力留在 `engine/` 和 `core/`，人设/业务/工具在各自 app 目录下自治。

---

## 3. 目录结构（镜像 moii 模式）

```
langgraph-server/
├── apps/
│   ├── moii/                  # 顾客端（已有）
│   └── bot8p/
│       ├── __init__.py
│       ├── main.py            # FastAPI 入口 + lifespan
│       ├── config.py          # ← 已有，扩展意图类别
│       ├── persona.md         # 人设描述（注入 router/skill prompt）
│       ├── agents/
│       │   └── base.py        # Agent 实现（参考 moii/agents/base.py）
│       ├── tools/
│       │   ├── __init__.py    # 触发 @register_tool 装饰器
│       │   ├── manager.py     # 店长端 6 个报表工具
│       │   ├── goods.py       # 商品 3 个（分类/库存/列表）
│       │   ├── order.py       # 订单 4 个（计价/列表/详情/创建）
│       │   └── config_write.py # 改配置（Phase 3.5，目前占位 stub）
│       ├── skills/
│       │   ├── _system/       # 系统兜底回复模板
│       │   ├── report/        # 报表查询（营收/班次/上座/会员）
│       │   ├── member/        # 会员相关（等级统计/充值排行）
│       │   ├── goods_query/   # 商品/库存查询
│       │   ├── order_query/   # 订单查询
│       │   ├── config_mod/    # 改配置（二次确认，依赖写 API）
│       │   └── chitchat/      # 闲聊/使用帮助
│       └── prompts/
│           ├── router.md      # 意图分类 prompt
│           └── system.md      # 全局系统 prompt
```

**设计说明**：
- `skills/` 目录结构与 moii 一致：`config.json` + `skill.md` + `tools.json`（+ 可选 `fast_paths.json`/`instant_answers.json`）
- `engine/skill_loader.py` 已支持 `set_skills_dir(Path)` 切换——main.py 指向自己的 skills 目录即可
- `tools/__init__.py` 通过 `import apps.bot8p.tools` 触发注册（和 moii 一致）

---

## 4. 上游层

### 4.1 认证
**零工作**，直接：
```python
from apps.moii.tools.upstream_auth import request_upstream_authed
```
- `UPSTREAM_AUTH_USERNAME/PASSWORD/ENABLED` 在 `core/config.py` 已定义
- `MENU_API_URL` 已经是店长端+商品+订单 API 的同一基址
- 店长端 API 是否需要独立的 `UPSTREAM_MANAGER_URL`？**不需要**，按《店长端 API.md》"13 接口同一服务"

### 4.2 工具清单（L1 MVP）

| # | 接口 | tool name | skill 归属 | 备注 |
|---|---|---|---|---|
| 1 | GET `/api/goods/categories` | `goods.categories` | goods_query | site_id 自注入 |
| 2 | GET `/api/goods/stock` | `goods.stock` | goods_query | 需 goods_id |
| 3 | GET `/api/goods/list` | `goods.list` | goods_query | 可按分类过滤 |
| 4 | POST `/api/order/calc-price` | `order.calc_price` | order_query | 试算，不落单 |
| 5 | GET `/api/order/list` | `order.list` | order_query | 最近 N 单 |
| 6 | GET `/api/order/detail` | `order.detail` | order_query | 按 order_code |
| 7 | POST `/api/order/create` | `order.create` | order_query | ⚠ 写操作，MVP 不开放调用 |
| 8 | GET `/api/manager/health` | `manager.health` | _system | 健康探针 |
| 9 | GET `/api/manager/current-shift-summary` | `manager.shift` | report | 核心报表 |
| 10 | GET `/api/manager/store-overview` | `manager.overview` | report | 上座率 |
| 11 | GET `/api/manager/revenue-stats` | `manager.revenue` | report | 营收 |
| 12 | GET `/api/manager/member-level-stats` | `manager.member_levels` | member | 会员等级 |
| 13 | GET `/api/manager/member-recharge-ranking` | `manager.recharge_rank` | member | 充值排行 |

**设计要点**：
- 所有工具返回 `{code, msg, data}`，上层统一按 `code != 200` 走错误分支
- 分→元、时间戳→可读时间在 tool 内完成（参考 `api-server/apps/billing/services.py` 的 `fen2yuan/fmt_yuan`）
- `site_id` 由 tool 内从 `UPSTREAM_AUTH_USERNAME` 注入，禁止 LLM 填（memory 规则）
- 第 7 个 `order.create` MVP 默认**不注册**到 tool_registry，避免被误触

---

## 5. skills 分层

### 5.1 MVP skills 目录（对应 `config.py::INTENT_CATEGORIES`）

| skill | 触发意图 | 涉及工具 | 举例用户话术 |
|---|---|---|---|
| `report` | revenue_query / shift_report | 9, 10, 11 | "今天赚了多少？"、"交班了吗？"、"上座率怎么样？" |
| `member` | member_query（新增） | 12, 13 | "会员等级分布"、"充值排行 top10" |
| `goods_query` | inventory_query | 1, 2, 3 | "可乐还有多少"、"今天卖出去什么" |
| `order_query` | 订单查询（新增） | 5, 6 | "最近 10 单"、"订单 XXX 查一下" |
| `config_mod` | config_modify | config_write.* | "把可乐涨到 5 元"（Phase 3.5） |
| `chitchat` | chitchat | 无 | "你能做什么"、"hi" |

注：`escalate_manage`（升级事件）和 `device_*`（设备状态/操作）在 memory 里定义了但上游 API 未覆盖，先搁置。

### 5.2 skill 文件约定（同 moii）
- `skill.md`：人设 + 业务规则 + 话术约束（给 LLM 的 system prompt）
- `config.json`：触发关键词 + 工具白名单 + 是否需二次确认
- `tools.json`：工具清单 + 参数 schema
- `fast_paths.json`（可选）：关键词直达不经 LLM 意图分类（如"交班"→`manager.shift`）
- `instant_answers.json`（可选）：faq 类短答

### 5.3 router 意图分类
**复用 `engine/nodes/router.py`**，只替换 prompt 与类别枚举：
- prompt 来源：`apps/bot8p/prompts/router.md`
- 类别枚举：`apps/bot8p/config.py::INTENT_CATEGORIES`（现已有 8 类，需补 `member_query` / `order_query`，移除 `device_*`）

---

## 6. 入口层（三入口）

### 6.1 HTTP 单轮 `/api/chat`
**MVP 先做**。形态：
```
POST /api/chat
{
  "query": "今天赚了多少？",
  "user_id": "manager-01",    # 店长账号（独立于顾客 paper_id）
  "session_id": "optional"    # 可选，多轮对话
}
→ {"reply": "...", "intent": "revenue_query", "tool_calls": [...], "session_id": "..."}
```
- 跑通后的第一个冒烟用例就用这个
- 字段跟 moii 的 Dify 兼容接口**不同**——店长端不走 Dify 兼容，单独定义更简洁的 contract

### 6.2 SSE 流式 `/api/chat/stream`
**MVP 后续做**。
- 长报表（如月度营收、会员充值排行 top100）分段输出
- 事件流：`intent` → `tool_call_start` → `tool_call_result` → `token` → `done`
- 复用 `apps/moii/dify_compat.py::handle_chat_streaming` 作为实现参考

### 6.3 企业微信/管理后台嵌入
**Phase 3 末期做**，形态待定：
- 选项 A：企业微信应用，复用 `/api/chat`，在企业微信回调层做消息转译
- 选项 B：管理后台 iframe 嵌入独立前端页面（Vue/React 聊天框）
- 决策推迟到 MVP 跑通后，根据店长实际使用场景选

---

## 7. 二次确认与审计

### 7.1 危险操作清单（`config.py::DANGEROUS_INTENTS`）
- `config_modify`：所有价格/时段/会员政策/区域修改
- 新增：订单相关写操作（`order.create` 不接入 agent，但如果未来接入需归此类）

### 7.2 二次确认流程
```
店长："把可乐涨到 5 元"
 → agent 识别 config_modify
 → 调 config_write.set_price(goods_id=..., new_price=500) 之前**暂停**
 → 返回 {"action": "confirm_required", "plan": {...}, "confirm_token": "..."}
店长："确认"
 → 携 confirm_token 再次请求
 → agent 走 tool，落审计
```

### 7.3 审计落库
**新建表** `bot8p_audit_log`（在 moii 库，不新建 schema）：
```sql
CREATE TABLE bot8p_audit_log (
  id bigserial PRIMARY KEY,
  operator_id varchar(64) NOT NULL,     -- 店长账号
  intent varchar(32) NOT NULL,
  tool_name varchar(64) NOT NULL,
  params jsonb NOT NULL,
  result jsonb,
  confirm_token varchar(64),
  status varchar(16) NOT NULL,          -- pending/confirmed/executed/failed/cancelled
  created_at timestamptz DEFAULT now(),
  executed_at timestamptz
);
CREATE INDEX idx_audit_operator_time ON bot8p_audit_log(operator_id, created_at DESC);
```
- MVP 阶段：只有查询类调用也落审计（write=false 的一律标 `status=executed`，不需 confirm）
- Phase 3.5：写操作走完整流程

---

## 8. 分阶段落地

### Phase 3.0 ── 骨架（占位可跑）
- [ ] `apps/bot8p/main.py` 按 moii 模式重写（lifespan + preload_skills + 指向 bot8p/skills）
- [ ] `apps/bot8p/tools/__init__.py` + `manager.py`（6 个店长报表 tool 全部 stub 返回 mock 数据）
- [ ] 5 个 skills 目录（`report`/`member`/`goods_query`/`order_query`/`chitchat`）最小 `skill.md` + `config.json` + `tools.json`
- [ ] `/api/chat` HTTP 单轮入口
- [ ] 本地启动 + curl 一次 "今天赚了多少" 走通回路（mock 数据）

### Phase 3.1 ── 接通上游
- [ ] `tools/manager.py` 调真实 `request_upstream_authed`（登录 + token）
- [ ] 生产站点验证 5 个报表接口全部可读
- [ ] 错误兜底：超时/上游 500/token 过期
- [ ] `bot8p_audit_log` 表建好，所有 tool 调用落库

### Phase 3.2 ── 增强交互
- [ ] SSE `/api/chat/stream`
- [ ] `fast_paths.json`：高频话术（"交班"/"今天营收"）绕过 LLM 分类
- [ ] 报表 prompt 调优：数字先给结论，再给明细；月度自动对比环比

### Phase 3.3 ── 嵌入
- [ ] 企业微信或后台嵌入（二选一）
- [ ] 店长账号体系（独立于顾客 paper_id）

### Phase 3.5 ── 改配置（依赖陈洪印补写 API）
- [ ] 上游写 API 需求清单交付陈洪印（本文档第 10 节）
- [ ] 写 API 就绪后：`tools/config_write.py` 实装
- [ ] `skills/config_mod/` 二次确认流程实装
- [ ] 回滚能力（把修改改回去）

### Phase 4+ ── L2-L5
不在本 MVP 规划中。数据采集（审计日志 + 上游报表缓存）本 MVP 就开始做，为 L3 skill 库和 L4 动态规划打底。

---

## 9. 依赖与风险

### 9.1 阻塞型依赖
| 风险 | 影响 | 缓解 |
|---|---|---|
| 上游写 API 未就绪 | Phase 3.5 无法开工 | 先做 3.0-3.2 的只读部分，并行向陈洪印提需求（第 10 节） |
| `UPSTREAM_AUTH_USERNAME` = 单一 site_id | 目前只支持单店部署 | 当前只有单店场景，多店延后 |
| `core/config.py::MENU_API_URL` 指向单一上游 | 同上 | 同上 |

### 9.2 技术风险
| 风险 | 影响 | 缓解 |
|---|---|---|
| router 误分类（营收 vs 会员） | 走错 skill | fast_paths 收高频词；定期回流真实对话做误分类评估 |
| 报表数据量大（如订单列表 1 万单） | token 爆 + 响应慢 | tool 层强制 limit，LLM 只看摘要 |
| 店长语气跟 moii 冲突 | 两边 prompt 互相干扰 | 各自 app 自治，`apps/moii/skills/*` 不被 bot8p 加载 |
| 写操作误触（Phase 3.5） | 生产事故 | 二次确认 + 审计 + 回滚能力三重保护 |

### 9.3 人力
- 主力：邓晖（唐超继续熟悉期，陈雪松不参与）
- 外部依赖：陈洪印（店长端写 API）

---

## 10. 改配置写 API 需求清单（发陈洪印）

> 这一节是给上游开发陈洪印看的——bot8p 实装改配置时需要以下写接口。**暂不实现**，先对齐。

### 10.1 MVP 必需
| # | 能力 | 方法/路径 | 参数 | 备注 |
|---|---|---|---|---|
| W1 | 修改商品价格 | `POST /api/manager/goods-price` | goods_id, price_id?, new_price(分), operator | 支持单规格 |
| W2 | 修改商品上下架 | `POST /api/manager/goods-status` | goods_id, status(0/1), operator | |
| W3 | 修改会员等级升降级阈值 | `POST /api/manager/member-level-threshold` | account_level, threshold_amount, operator | 每个等级对应的累计消费门槛 |
| W4 | 修改时段计费策略 | `POST /api/manager/billing-period` | period_id, start_time, end_time, rate, operator | 夜间/白班等时段单价 |
| W5 | 修改区域单价 | `POST /api/manager/area-rate` | area_id, rate, operator | VIP/普通区差异定价 |

### 10.2 通用约束
- 全部返回 `{code, msg, data: {change_id, before, after}}`，便于审计和回滚
- 带 `operator`（店长账号）字段，上游可做权限校验
- 幂等：重复提交同一 `change_id` 只生效一次
- 支持查询历史修改 `GET /api/manager/change-history?range_type=...`

### 10.3 Phase 4+ 可选（动态规划需要）
- 促销活动管理（创建/暂停/删除）
- 优惠券生成/批量下发
- 会员召回消息推送

---

## 11. 待决定项（需要后续对齐）

| # | 问题 | 需要谁拍板 |
|---|---|---|
| Q1 | 企业微信 vs 后台嵌入，MVP 选哪个？ | 邓晖/产品 |
| Q2 | 店长账号体系独立 or 复用既有后台？ | 邓晖 |
| Q3 | `memory/` 要不要接入 bot8p（记住店长历史偏好）？ | MVP 先不接，Phase 4 再评估 |
| Q4 | 报表的缓存策略（营收 5 分钟缓存？）？ | 上线后按上游压力调 |
| Q5 | `/api/chat` contract 是不是要兼容 Dify 格式？ | 如果要走 Dify/企微会话编排则要，否则独立 |

---

## 12. 结束语

本规划的核心判断：
1. **engine/ 已完备**，bot8p 的工作量主要在 tools + skills + prompt，不碰引擎
2. **只读先行**（13 个接口里 12 个只读），写能力阻塞在上游，不影响 MVP 进度
3. **审计+二次确认从 Phase 3.1 就开始**，为 L4 动态规划打数据底
4. **人设与 moii 严格隔离**，避免交叉污染

下一步实际动工时，按 Phase 3.0 起步，每个 phase 结束做一次 demo 确认再进下一步。
