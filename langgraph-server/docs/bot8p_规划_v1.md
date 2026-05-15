# 8P 店长端（bot8p）MVP 规划 v1

> 定稿日期：2026-04-21
> 范围：仅规划，暂不实现
> 参考决策：memory `project_shopkeeper_scope.md` + 2026-04-21 决策 + 《店长端 API.md》13 接口核查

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
| `engine/` | 完整复用 | graph/router/skill_loader/tool_registry/intent_cache/decision_engine 全部 app-agnostic |
| `apps/moii/tools/upstream_auth.py` | 直接 import | login + token 缓存 + 响应解密已就绪 |
| `apps/moii/tools/http_helper.py` | 直接 import | `request_upstream(path, method, body)` 封装 |
| `core/` | 直接 import | config/db_pool/request_id/version |
| `memory/` | 可选 | 店长端是否需要跨会话记忆（如"上次提到的价格调整"）待定 |
| `apps/moii/skills/*` | 不复用 | 人设、场景完全不同，全部另写 |
| `apps/moii/tools/billing|food|fault|...` | 不复用 | 面向顾客的工具；单会员查询作为 Phase 3.2+ 扩展候选时再决定是否 import 复用 |

**原则**：app-agnostic 的基础能力留在 `engine/` 和 `core/`，人设/业务/工具在各自 app 目录下自治。

---

## 3. 能力地图（店长视角）

按店长使用场景分类，标注话术 / 上游接口 / 所属 skill。这是 PM 层面的"bot8p 能做什么"功能清单，也是 skills 分层（第 6 节）的设计依据。

### A. 经营日常巡检（最高频）

| 功能 | 店长话术 | 上游接口 | skill |
|---|---|---|---|
| 实时看当前班次 | "这班收了多少？收了多少现金？" | #9 shift-summary | shift |
| 全店在线快照 | "多少人在？上座率多少？各区怎么样？" | #10 store-overview | report |
| 周期营收 | "今天赚多少？这周呢？这个月呢？" | #11 revenue-stats | report |
| 业务类型分解 | "网费/商品/团购各占多少？" | #11 `sales_by_type` | report |
| 支出/净营收 | "扣掉支出净赚多少？钱花在哪？" | #11 `net_revenue`/`expend_by_type` | report |

### B. 交接班场景

| 功能 | 店长话术 | 上游接口 | skill |
|---|---|---|---|
| 一键交班报告 | "我要交班了，给我汇总" | #9 全字段 | shift |
| 资金流闭环 | "上班留多少+收多少-上交多少=留多少" | #9 `settlement_summary` | shift |
| 支付渠道占比 | "现金/在线/三方/会员账户各占多少？" | #9 `channel_summary` | shift |
| 支付终端来源 | "多少从收银/客户机/APP/小程序来？" | #9 `payment_source_summary` | shift |
| 当班人员 | "这班谁值班？下一班谁？" | #9 `current_shifts` | shift |

### C. 会员管理

| 功能 | 店长话术 | 上游接口 | skill |
|---|---|---|---|
| 等级分布 | "银卡/金卡各多少？本月新增多少？" | #12 member-level-stats | member |
| 充值排行 | "本月充得最多的 10 个？" | #13 recharge-ranking | member |
| 流失预警（推理） | "上次 top10 这个月没出现的" | #13 × 2（跨时段对比） | insight |

### D. 商品与库存

| 功能 | 店长话术 | 上游接口 | skill |
|---|---|---|---|
| 分类盘点 | "店里卖哪些？按分类列一下" | #1 categories + #3 list | goods_query |
| 库存查询 | "可乐还有多少？哪个仓库？" | #2 stock | goods_query |
| 规格/小料/活动查 | "可乐有几种规格？有活动吗？" | #3 list (`price_info`/`material_infos`/`activity_info`) | goods_query |
| 热销/推荐识别 | "哪些是热销？哪些在推荐位？" | #3 (`is_hote`/`is_recomme`) | goods_query |
| 套餐详情 | "全选套餐里包含什么？" | #3 (`goods_infos`) | goods_query |
| 订单试算 | "这几样加起来多少？活动生效吗？" | #4 calc-price | order_query |

### E. 订单追溯

| 功能 | 店长话术 | 上游接口 | skill |
|---|---|---|---|
| 最近订单流水 | "最近 10 单都是啥？" | #5 order/list | order_query |
| 订单详情 | "订单 XXX 查一下" | #6 order/detail | order_query |
| 异常订单排查 | "找出未完成的订单" | #5（`order_status=1` 过滤） | order_query |

### F. 洞察（多接口组合推理，由 agent 自主编排）

| 功能 | 说明 | skill |
|---|---|---|
| 环比/同比 | 两次 `revenue-stats` 对比（本月 vs 上月、本周 vs 上周） | insight |
| 渠道健康度 | `channel_summary` 三方占比超阈值（>40%）提醒 | insight |
| 会员活跃率 | `member-level-stats.new_member_count / total_member_count` | insight |
| 品类贡献度 | `sales_by_type` 各业务类型占比排序 | insight |
| 分时段对比 | `range_type=custom` 查早/午/晚/夜各段营收 | insight |
| 分区经营 | `areas` 各区上座率/人数差异对比 | insight |
| 上座率异常预警 | `store-overview` 定时轮询，跌破阈值报警 | insight |

### G. 知识问答（FAQ，走文档检索，不依赖上游接口）

| 话题 | 来源文档 | skill |
|---|---|---|
| 计费与会员规则 | `计费与会员规则.md` | knowledge |
| 团购核销规则 | `团购核销规则.md` | knowledge |
| 故障排查指引 | `故障排查.md` | knowledge |
| 用户端操作指南 | `用户端操作指南.md` | knowledge |

### H. 暂做不了（上游无写 API，阻塞）

- 改价格 / 改上下架
- 改会员等级阈值 / 区域单价 / 时段计费
- 创建促销活动 / 发券 / 批量会员召回
- 开班/交班/锁班次的写操作
- 员工/权限管理
- 设备管理（重启客户机/清理会话）
- 下单写入（`/api/order/create` 存在但 MVP 不开放 agent 调用）

### I. Phase 3.2+ 扩展候选

| 功能 | 说明 | 方案 |
|---|---|---|
| 查单会员余额/流水 | "张三（卡号 XXX）的余额和消费记录" | 复用 moii 的计费 API 工具 #1/2/4 |
| 单客户机实时状态 | "PC003 现在谁在用？" | 复用 moii 的 queryClientUser |
| 发短信/通知 | 会员召回、到期提醒 | 需新接入短信/公众号通道 |

**决策**：MVP 不启用 I 类，避免和 moii 的工具集耦合；需要时再用 `from apps.moii.tools.billing import ...` 最小引用。

---

## 4. 目录结构（镜像 moii 模式）

```
langgraph-server/
├── apps/
│   ├── moii/                  # 顾客端（已有）
│   └── bot8p/
│       ├── __init__.py
│       ├── main.py            # FastAPI 入口 + lifespan
│       ├── config.py          # 已有，扩展意图类别
│       ├── persona.md         # 人设描述（注入 router/skill prompt）
│       ├── agents/
│       │   └── base.py        # Agent 实现（参考 moii/agents/base.py）
│       ├── tools/
│       │   ├── __init__.py    # 触发 @register_tool 装饰器
│       │   ├── manager.py     # 店长端 6 个报表工具
│       │   ├── goods.py       # 商品 3 个（分类/库存/列表）
│       │   ├── order.py       # 订单查询 3 个（calc/list/detail；create MVP 不注册）
│       │   └── config_write.py # 改配置（Phase 3.5，目前占位 stub）
│       ├── skills/
│       │   ├── _system/       # 系统兜底回复
│       │   ├── shift/         # 交接班
│       │   ├── report/        # 营收 + 全店概览
│       │   ├── member/        # 等级分布 + 充值排行
│       │   ├── goods_query/   # 商品/库存/规格
│       │   ├── order_query/   # 订单列表/详情/试算
│       │   ├── insight/       # 跨接口组合推理
│       │   ├── knowledge/     # 业务规则 FAQ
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

## 5. 上游层

### 5.1 认证
bot8p 自有一份鉴权模块（与 moii 完全解耦）：
```python
from apps.bot8p.tools.auth import auth_request
```
- 严格按《商品 API 认证.md》：先调上游 `/api/auth/test-encrypt` 算二次加密密码，再调 `/api/auth/login` 拿 token；不在本地用 SHA256 算密码 hash
- `UPSTREAM_AUTH_USERNAME/PASSWORD/ENABLED` 在 `core/config.py` 已定义
- `MENU_API_URL` 已经是店长端 + 商品 + 订单 API 的同一基址
- bot8p 持有独立的进程内 token 缓存，不与 moii 共享；moii 顾客侧鉴权完全不变
- 不需要独立 `UPSTREAM_MANAGER_URL`（按《店长端 API.md》"13 接口同一服务"）

### 5.2 工具清单（L1 MVP，全部 13 个 + 1 个健康探针）

| # | 接口 | tool name | 所属 skill | 备注 |
|---|---|---|---|---|
| 1 | GET `/api/goods/categories` | `goods.categories` | goods_query | site_id 自注入 |
| 2 | GET `/api/goods/stock` | `goods.stock` | goods_query | 需 goods_id |
| 3 | GET `/api/goods/list` | `goods.list` | goods_query | 可按分类过滤 |
| 4 | POST `/api/order/calc-price` | `order.calc_price` | order_query | 试算，不落单 |
| 5 | GET `/api/order/list` | `order.list` | order_query | 最近 N 单 |
| 6 | GET `/api/order/detail` | `order.detail` | order_query | 按 order_code |
| 7 | POST `/api/order/create` | — | — | MVP 不注册，避免误触 |
| 8 | GET `/api/manager/health` | `manager.health` | _system | 健康探针 |
| 9 | GET `/api/manager/current-shift-summary` | `manager.shift` | shift | 交班核心 |
| 10 | GET `/api/manager/store-overview` | `manager.overview` | report | 上座率 |
| 11 | GET `/api/manager/revenue-stats` | `manager.revenue` | report + insight | 营收（insight 里会调多次做对比） |
| 12 | GET `/api/manager/member-level-stats` | `manager.member_levels` | member + insight | 等级统计 |
| 13 | GET `/api/manager/member-recharge-ranking` | `manager.recharge_rank` | member + insight | 充值排行 |

**工具层设计要点**：
- 统一返回 `{code, msg, data}`，上层按 `code != 200` 走错误分支
- 分→元、时间戳→可读时间在 tool 内完成（参考 `api-server/apps/billing/services.py::fen2yuan/fmt_yuan`）
- `site_id` 由 tool 内从 `UPSTREAM_AUTH_USERNAME` 注入，禁止 LLM 填（memory 规则）
- `manager.revenue` / `manager.member_levels` / `manager.recharge_rank` 的 `range_type` 参数需放开给 agent，由 insight skill 按需传 today/week/month/custom
- 第 7 个 `order.create` 不装饰 `@register_tool`，避免被 LLM 误触

---

## 6. skills 分层

### 6.1 skills 目录（9 个 skill，对应能力地图 A-G + 改配置 + 闲聊）

| skill | 覆盖能力 | 涉及工具 | 典型话术 | MVP 优先级 |
|---|---|---|---|---|
| `shift` | B. 交接班 | #9 | "我要交班了" / "这班收入多少" | P0 |
| `report` | A. 日常巡检 | #10, #11 | "今天赚多少" / "上座率" | P0 |
| `member` | C. 会员（基础） | #12, #13 | "充值排行" / "会员等级分布" | P0 |
| `goods_query` | D. 商品/库存 | #1, #2, #3 | "可乐还有多少" / "套餐里有什么" | P0 |
| `order_query` | E. 订单 + 订单试算 | #4, #5, #6 | "最近 10 单" / "订单 XXX" | P1 |
| `insight` | F. 跨接口推理 | #11 × 2, #12, #13, #10 | "本月 vs 上月" / "渠道健康度" | P1 |
| `knowledge` | G. 业务规则 FAQ | 无（RAG / instant_answers） | "团购怎么核销" / "会员升级规则" | P1 |
| `config_mod` | H. 改配置（Phase 3.5） | `config_write.*` | "把可乐涨到 5 元" | P2（阻塞于写 API） |
| `chitchat` | 闲聊/使用帮助 | 无 | "你能做什么" / "hi" | P0 |

**优先级说明**：
- P0（Phase 3.0-3.1 必做）：`shift` + `report` + `member` + `goods_query` + `chitchat`，能覆盖 80% 店长日常问答
- P1（Phase 3.2 增强）：`order_query` + `insight` + `knowledge`，让 agent 会"算"和会"背规则"
- P2（Phase 3.5 阻塞）：`config_mod`，等陈洪印写 API 就绪

### 6.2 skill 文件约定（同 moii）
- `skill.md`：人设 + 业务规则 + 话术约束（给 LLM 的 system prompt）
- `config.json`：触发关键词 + 工具白名单 + 是否需二次确认
- `tools.json`：工具清单 + 参数 schema
- `fast_paths.json`（可选）：关键词直达不经 LLM 意图分类（如"交班"→`manager.shift`）
- `instant_answers.json`（可选）：faq 类短答

### 6.3 意图分类（router）
**复用 `engine/nodes/router.py`**，只替换 prompt 与类别枚举：
- prompt 来源：`apps/bot8p/prompts/router.md`
- 类别枚举（更新后的 `apps/bot8p/config.py::INTENT_CATEGORIES`）：
  - `shift_report` → shift
  - `revenue_query` → report
  - `member_query` → member
  - `inventory_query` → goods_query
  - `order_query` → order_query（新增）
  - `insight_query` → insight（新增）
  - `faq` → knowledge（新增）
  - `config_modify` → config_mod（Phase 3.5）
  - `chitchat` → chitchat

**移除原有**：`escalate_manage` / `device_status` / `device_operate`（上游 API 未覆盖，MVP 搁置）

---

## 7. 入口层（三入口）

### 7.1 HTTP 单轮 `/api/chat`
**MVP 先做**。
```
POST /api/chat
{
  "query": "今天赚了多少？",
  "user_id": "manager-01",    # 店长账号（独立于顾客 paper_id）
  "session_id": "optional"    # 可选，多轮对话
}
→ {"reply": "...", "intent": "revenue_query", "tool_calls": [...], "session_id": "..."}
```
- 冒烟用例用这个
- 字段跟 moii 的 Dify 兼容接口**不同**——店长端不走 Dify 兼容

### 7.2 SSE 流式 `/api/chat/stream`
**MVP 后续做**。
- 长报表（月度营收、会员充值 top100）分段输出
- 事件流：`intent` → `tool_call_start` → `tool_call_result` → `token` → `done`
- 实现参考 `apps/moii/dify_compat.py::handle_chat_streaming`

### 7.3 企业微信/管理后台嵌入
**Phase 3.3 做**，形态待定：
- 选项 A：企业微信应用，复用 `/api/chat`，回调层做消息转译
- 选项 B：管理后台 iframe 嵌入独立聊天页
- 决策推迟到 MVP 跑通后，根据店长实际使用场景选

---

## 8. 二次确认与审计

### 8.1 危险操作清单（`config.py::DANGEROUS_INTENTS`）
- `config_modify`：所有价格/时段/会员政策/区域修改
- 未来若接入订单/设备写操作，归此类

### 8.2 二次确认流程
```
店长："把可乐涨到 5 元"
 → agent 识别 config_modify
 → 调 config_write.set_price(goods_id=..., new_price=500) 之前暂停
 → 返回 {"action": "confirm_required", "plan": {...}, "confirm_token": "..."}
店长："确认"
 → 携 confirm_token 再次请求
 → agent 走 tool，落审计
```

### 8.3 审计落库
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
- MVP 阶段：查询类调用也落审计（write=false 一律 `status=executed`，不需 confirm）
- Phase 3.5：写操作走完整流程

---

## 9. 分阶段落地

### Phase 3.0 ── 骨架（占位可跑）
- [ ] `apps/bot8p/main.py` 按 moii 模式重写（lifespan + preload_skills + 指向 bot8p/skills）
- [ ] `apps/bot8p/tools/__init__.py` + `manager.py` + `goods.py`（P0 工具用 mock 数据 stub）
- [ ] 5 个 P0 skills 目录（`shift`/`report`/`member`/`goods_query`/`chitchat`）最小文件
- [ ] `/api/chat` HTTP 单轮入口
- [ ] 本地 curl 一次 "今天赚了多少" 走通回路（mock 数据）

### Phase 3.1 ── 接通上游 + 审计
- [ ] P0 工具全部改调真实 `auth_request`
- [ ] 生产站点验证 5 个核心报表接口全部可读
- [ ] 错误兜底：超时/上游 500/token 过期
- [ ] `bot8p_audit_log` 表建好，所有 tool 调用落库
- [ ] `shift` skill 用真实交班数据出一份完整汇报 demo

### Phase 3.2 ── 增强交互（P1 skills）
- [ ] `order_query` skill + 3 个订单工具
- [ ] `insight` skill（环比/渠道健康度/品类贡献度几个典型推理用例）
- [ ] `knowledge` skill + 4 份业务文档的 RAG/instant_answers 落库
- [ ] SSE `/api/chat/stream`
- [ ] `fast_paths.json`：高频话术（"交班"/"今天营收"）绕过 LLM 分类

### Phase 3.3 ── 嵌入
- [ ] 企业微信或后台嵌入（二选一）
- [ ] 店长账号体系（独立于顾客 paper_id）

### Phase 3.5 ── 改配置（依赖陈洪印补写 API）
- [ ] 上游写 API 需求清单交付陈洪印（第 11 节）
- [ ] 写 API 就绪后：`tools/config_write.py` 实装
- [ ] `skills/config_mod/` 二次确认流程实装
- [ ] 回滚能力（把修改改回去）

### Phase 4+ ── L2-L5
不在本 MVP 规划。数据采集（审计日志 + 上游报表缓存）本 MVP 就开始做，为 L3 skill 库和 L4 动态规划打底。

---

## 10. 依赖与风险

### 10.1 阻塞型依赖
| 风险 | 影响 | 缓解 |
|---|---|---|
| 上游写 API 未就绪 | Phase 3.5 无法开工 | 先做 3.0-3.2 只读部分，并行向陈洪印提需求（第 11 节） |
| `UPSTREAM_AUTH_USERNAME` = 单一 site_id | 只支持单店 | 当前只有单店场景，多店延后 |
| `core/config.py::MENU_API_URL` 指向单一上游 | 同上 | 同上 |

### 10.2 技术风险
| 风险 | 影响 | 缓解 |
|---|---|---|
| router 误分类（营收 vs 会员 vs 交班） | 走错 skill | fast_paths 收高频词；定期回流真实对话做误分类评估 |
| 报表数据量大（订单列表 1 万单） | token 爆 + 响应慢 | tool 层强制 limit，LLM 只看摘要 |
| insight 推理组合爆炸 | 一次问话多次上游调用 | 每次 agent 调用最多 3 次 tool；insight skill 在 prompt 里明确预算 |
| 店长语气跟 moii 冲突 | prompt 互相干扰 | 各自 app 自治，`apps/moii/skills/*` 不被 bot8p 加载 |
| 写操作误触（Phase 3.5） | 生产事故 | 二次确认 + 审计 + 回滚三重保护 |

### 10.3 人力
- 主力：邓晖（唐超继续熟悉期，陈雪松不参与）
- 外部依赖：陈洪印（店长端写 API）

---

## 11. 改配置写 API 需求清单（发陈洪印）

> 暂不实现，先对齐。bot8p 实装改配置时需要以下写接口。

### 11.1 MVP 必需
| # | 能力 | 方法/路径 | 参数 | 备注 |
|---|---|---|---|---|
| W1 | 修改商品价格 | `POST /api/manager/goods-price` | goods_id, price_id?, new_price(分), operator | 支持单规格 |
| W2 | 修改商品上下架 | `POST /api/manager/goods-status` | goods_id, status(0/1), operator | |
| W3 | 修改会员等级升降级阈值 | `POST /api/manager/member-level-threshold` | account_level, threshold_amount, operator | 累计消费门槛 |
| W4 | 修改时段计费策略 | `POST /api/manager/billing-period` | period_id, start_time, end_time, rate, operator | 夜间/白班单价 |
| W5 | 修改区域单价 | `POST /api/manager/area-rate` | area_id, rate, operator | VIP/普通区差异 |

### 11.2 通用约束
- 全部返回 `{code, msg, data: {change_id, before, after}}`，便于审计和回滚
- 带 `operator`（店长账号）字段，上游可做权限校验
- 幂等：重复提交同一 `change_id` 只生效一次
- 支持查询历史修改 `GET /api/manager/change-history?range_type=...`

### 11.3 Phase 4+ 可选（动态规划需要）
- 促销活动管理（创建/暂停/删除）
- 优惠券生成/批量下发
- 会员召回消息推送

---

## 12. 待决定项

| # | 问题 | 需要谁拍板 |
|---|---|---|
| Q1 | 企业微信 vs 后台嵌入，MVP 选哪个？ | 邓晖/产品 |
| Q2 | 店长账号体系独立 or 复用既有后台？ | 邓晖 |
| Q3 | `memory/` 要不要接入 bot8p（记住店长历史偏好）？ | MVP 先不接，Phase 4 再评估 |
| Q4 | 报表缓存策略（营收 5 分钟缓存？） | 上线后按上游压力调 |
| Q5 | `/api/chat` contract 是否兼容 Dify 格式？ | 若要走 Dify/企微会话编排则要，否则独立 |
| Q6 | I 类扩展（单会员查询）何时启用？ | Phase 3.2 末看需求 |
| Q7 | insight skill 的"预警阈值"由谁设定？ | 店长 via 配置 or 硬编码？建议配置化，但配置接口待定 |

---

## 13. 结束语

核心判断：
1. **engine/ 已完备**，bot8p 的工作量集中在 tools + skills + prompt，不碰引擎
2. **只读能力已覆盖店长 80% 的问答型诉求**（A-G 能力域），13 个接口里 12 个只读足够做 MVP
3. **真正的瓶颈是"改"的写 API**（H 类），阻塞在陈洪印侧，W1-W5 清单已就绪
4. **insight skill 是 MVP 的差异化亮点**——跨接口推理（环比/渠道健康度/品类贡献度）是店长最想要但最不容易自己算的
5. **审计+二次确认从 Phase 3.1 就开始**，为 L4 动态规划打数据底
6. **人设与 moii 严格隔离**，避免交叉污染

下一步实际动工时，按 Phase 3.0 起步，每 phase 结束做一次 demo 确认再进下一步。
