# bot8p（八哥·店长 Agent）后端接口文档 — 前端对接版

> 适用对象：开发 bot8p 店长端前端网页的工程师。
> 本文只覆盖 **bot8p 服务对外暴露的 HTTP 接口** 及前端渲染所需的数据形态，不含上游/告警/工具内部实现。
> 字段级的「业务内层」契约见同目录 [`店长端 API.md`](./店长端%20API.md)（上游 13 个接口的完整字段表），本文在工具目录处给出章节引用。
>
> 代码出处：`apps/bot8p/main.py`（端点/鉴权/限流/SSE）、`apps/bot8p/auth_operator.py`（鉴权）、`apps/bot8p/fast_path.py`（直达）、`apps/bot8p/tools/*.py`（工具数据形态）。

---

## 1. 服务概览

| 项 | 值 |
| --- | --- |
| 服务名 | `langgraph-bot8p`（人设：八哥） |
| 监听端口 | `8200`（`SERVER_PORT`，`apps/bot8p/config.py`） |
| 协议 | HTTP / 同步 JSON + SSE 流式 |
| 在线文档 | `GET /docs`、`GET /openapi.json`（仅非生产；`DEPLOY_ENV=PRODUCTION` 时关闭） |
| CORS 来源 | `CORS_ORIGINS` 环境变量，默认 `http://localhost:3001,http://localhost` |

对外端点共 4 个：

| 方法 | 路径 | 用途 | 鉴权 |
| --- | --- | --- | --- |
| `POST` | `/api/chat` | 单轮同步对话 | 需要 |
| `POST` | `/api/chat/stream` | 单轮流式对话（SSE） | 需要 |
| `GET` | `/api/alerts` | 告警 feed（只读） | 需要 |
| `GET` | `/health` | 健康探针 | **免鉴权** |

> ⚠️ **想渲染数据卡片（widget）必须用 `/api/chat/stream`。** `/api/chat` 的响应只回文本 `reply` + 工具名 `tool_calls`，**不带任何工具数据**。结构化数据只在 SSE 的 `tool_call_result` 事件里下发。

---

## 2. 鉴权

每个请求（除 `/health` 与非生产下的 `/docs`、`/openapi.json`）必须带两个头：

```http
Authorization: Bearer <operator_token>
X-Operator-Id: <operator_id>
```

- 两者校验逻辑见 `auth_operator.resolve_operator`：按 `operator_id` 从 `bot8p_operators` 表查出 `token_bcrypt`，用 bcrypt 校验 token。
- **没有登录/发 token 的接口。** `operator_id` 与原始 `token` 由运维侧用 `rotate_operator_token.py` 预置（写入 `bot8p_operators` 表），前端通过带外渠道拿到后保存，随每次请求带上。
- 鉴权成功后服务内部持有一个 `OperatorScope`：`{ operator_id, store_ids: string[], role }`。

### 失败响应

| 状态码 | body | 触发条件 |
| --- | --- | --- |
| `401` | `{"error": "unauthorized"}` | token/operator_id 缺失或不匹配 |
| `403` | `{"error": "forbidden"}` | query 带的 `store_id` 不在该 operator 的 `store_ids` 内（仅对带 `store_id` query 参数的 GET 类请求生效；`/api/chat` 走 §6 的 D2 校验） |

> CORS 预检：浏览器跨域必须放行 `X-Operator-Id` 头（服务端已在 `allow_headers` 配置）。允许方法仅 `GET / POST / OPTIONS`。

---

## 3. 限流

- 维度：**按 `operator_id`**（鉴权成功后）。
- 阈值：默认 **30 次 / 60 秒**（`RATE_LIMIT_CHAT` 可调，窗口 `RATE_LIMIT_WINDOW=60s`）。
- 超限响应：`429`，body `{"error": "请求太频繁，请稍后再试"}`。

---

## 4. 通用数据约定（务必先读）

### 4.1 工具返回的「双层 data」嵌套 ⚠️

`tool_call_result` 事件里的 `data` 字段，是工具 handler 的**原始返回值**，未拆上游信封。对不同工具家族形态不同：

| 工具家族 | `tool_call_result.data` 的形态 | 取业务字段 |
| --- | --- | --- |
| `manager.*` / `order.*` / `goods.*` | 上游信封 `{ code, msg, data: <业务内层> }` | 读 **`evt.data.data`** |
| `knowledge.retrieve` | 直接 `{ chunks, total }`（**无** code/msg 包裹） | 读 `evt.data` |

> 即：SSE 帧本身是 `event: tool_call_result\ndata: {"tool":..., "data": <上面这一层>}`。前端拿到 `frame.data.data` 才是 manager/order/goods 的上游信封，`frame.data.data.data` 才是业务内层。命名重复，渲染时按家族区分。
>
> 注：服务内部 reply 合成链路（`responder.collect_tool_results`）会剥一层信封用于 schema/数字校验，但**那不影响下发到前端的 SSE `data`**——前端永远拿原始信封。

### 4.2 金额单位（分 → 元）

上游金额一律「分」（整数）。工具层做了两种**不一致**的转换，前端需分别处理：

| 工具家族 | 转换方式（`apps/bot8p/tools/`） | 结果 |
| --- | --- | --- |
| `manager.*` | `_enrich_fen_fields`：**新增** `*_yuan` 字符串字段，原始分字段保留 | `net_revenue: 12345` 旁边多出 `net_revenue_yuan: "123.45元"`。规则：`*_amount` / `*_fen` / 白名单 `net_revenue` |
| `goods.*` | `_format_prices`：把 `sale_price` **原地替换**成 `"X.XX元"` 字符串 | `sale_price: 500` → `sale_price: "5.00元"` |
| `order.*` | `_format_prices`：把 `*_price` / `pay_amount` / `total_amount` **原地替换**成 `"X.XX元"` 字符串 | `total_price: 12345` → `total_price: "123.45元"` |

> 后果：manager 家族同时有「分」和「元字符串」两套字段；goods/order 家族原始「分」字段已被替换为元字符串，拿不到原始整数。

---

## 5. `GET /health`

免鉴权。返回：

```json
{ "status": "ok", "app": "langgraph-bot8p", "persona": "八哥", "version": "0.1.0" }
```

---

## 6. `POST /api/chat`（同步）

### 请求体

```json
{ "query": "今天营收多少", "user_id": "", "session_id": "" }
```

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `query` | `string` | 是 | 店长问句 |
| `user_id` | `string` | 否 | 展示用名（缺省 "店长"）。**身份不由此决定**——operator 身份只取自鉴权头 |
| `session_id` | `string` | 否 | 多轮会话 ID；缺省由服务端生成 UUID 并在响应回传。同一 session 续传可恢复上一轮澄清上下文（sticky clarify） |

### 响应体

```json
{ "reply": "今天营收 1234.56 元……", "intent": "revenue_query", "tool_calls": ["manager.revenue"], "session_id": "..." }
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `reply` | `string` | 给店长展示的合成文本（已做 PII 脱敏；chitchat 超 60 字截断） |
| `intent` | `string` | 命中的意图，见 §9 |
| `tool_calls` | `string[]` | 本轮调用过的工具名（**仅名字，无数据**） |
| `session_id` | `string` | 回传，供下一轮续传 |

### 错误与兜底（HTTP 仍为 200，差异体现在 `reply`）

graph 执行异常时不抛 HTTP 错误，而是回兜底文案：

| 场景 | reply 文案 |
| --- | --- |
| 无权访问门店（D2：site_id ∉ store_ids） | `无权访问该门店数据。` |
| LLM 超时 | `大脑转得慢了点，刚才那条再说一次？` |
| 上游超时 | `上游响应超时，刚才那条可以稍后再问~` |
| 上游不稳（UpstreamError） | `后端暂时不稳，待会儿再试。` |
| 业务限制（BusinessError） | 该错误文案，或 `这条暂时没法处理，请联系管理员。` |
| 全部工具失败 / 空回复 | 按错误关键词归类的兜底（配置问题/超时/后端不稳/`暂时没有获取到数据，请稍后重试。`） |
| 其它未知异常 | `数据获取暂时出了点问题，请稍后再试。` |

---

## 7. `POST /api/chat/stream`（SSE 流式）

请求体同 §6。响应 `Content-Type: text/event-stream`，附加头 `Cache-Control: no-cache`、`X-Accel-Buffering: no`、`Connection: keep-alive`。

帧格式：`event: <name>\ndata: <JSON>\n\n`（JSON 用 UTF-8、`ensure_ascii=false`）。

### 事件序列

```
intent → (tool_call_start → tool_call_result)* → token* → done
```

#### `intent`
意图识别完成。
```json
{ "intent": "revenue_query", "confidence": 0.92 }
```
- fast_path 直达命中时额外带 `"fast_path": true` 且 `confidence: 1.0`。
- 出错时 `intent: "error"`、`confidence: 0.0`。

#### `tool_call_start`
每次工具调用前。
```json
{ "tool": "manager.revenue", "args": { "range_type": "today" } }
```

#### `tool_call_result`
工具调用结果——**前端渲染 widget 的数据源**。
```json
{ "tool": "manager.revenue", "success": true, "error": "", "data": { "code": 200, "msg": "...", "data": { "sales_amount": 12345, "net_revenue_yuan": "123.45元", "...": "..." } } }
```
- `data` 形态见 §4.1（manager/order/goods 是 `{code,msg,data}`，knowledge 是 `{chunks,total}`）。
- 失败时 `success: false`、`error` 为文案、`data` 多为 `null`。

#### `token`
LLM 输出逐字下发（按字符切片，前端拼接即得完整 `reply`）。
```json
{ "token": "今" }
```

#### `done`
结束帧。
```json
{ "latency_ms": 832, "session_id": "...", "intent": "revenue_query" }
```
- fast_path 路径：`{ latency_ms, session_id, fast_path: true }`（无 `intent` 键）。
- 出错路径：`{ error: "timeout" | "upstream" | "exception" | "forbidden", session_id }`，且此前已下发 `intent:error` + 兜底文案的 `token` 序列。

### 鉴权失败的流式表现
- 401/403（头部级）在中间件层直接返回 JSON，不进入 SSE。
- D2 门店越权（site_id ∉ store_ids）会进入 SSE：先 `intent:error`，再逐字下发 `无权访问该门店数据。`，最后 `done` 带 `error: "forbidden"`。

---

## 8. 工具数据形态目录（widget 渲染依据）

下表给出每个 LLM 可调工具的：工具名、所属意图、入参、`tool_call_result.data` 的**业务内层**（即 §4.1 拆完信封后的那层）关键字段。完整字段表见 [`店长端 API.md`](./店长端%20API.md) 对应章节。

> 提醒：manager/order/goods 的业务内层位于 `frame.data.data.data`（信封 + SSE 包裹）；下表「关键字段」均指业务内层。

### 8.1 manager.*（经营数据）

| 工具 | 意图 | 入参 | 业务内层关键字段 | API.md 章节 |
| --- | --- | --- | --- | --- |
| `manager.shift` | shift_report / insight_query | 无 | `settlement_summary`、`income_summary`、`channel_summary`、`payment_source_summary`、`current_shifts[]`、`shift_count`（含 `*_yuan` 衍生字段，如 `settlement_summary.current_shift_revenue_amount_yuan`、`channel_summary.cash_amount_yuan`） | §9 当前班次汇总 |
| `manager.overview` | revenue_query / insight_query | 无 | 实时上座概览：`online_users`、`empty_seats`、`seat_occupancy_rate_percent`、区域明细 | §10 全店在线概览 |
| `manager.revenue` | revenue_query / insight_query | `range_type`(today/week/month/custom，默认 today)，custom 时 `start_datetime`/`end_datetime`(`YYYY-MM-DD HH:MM:SS`) | `sales_amount`、`expend_amount`、`net_revenue`、`sales_count`、`sales_by_type[]`、`expend_by_type[]`（+ `*_yuan`） | §11 营收数据统计 |
| `manager.member_levels` | member_query / insight_query | `range_type`(默认 month)、custom 起止 | `total_member_count`、`new_member_count`、`levels[]` | §12 会员等级统计 |
| `manager.recharge_rank` | member_query / insight_query | `limit`(默认10,最大100)、`range_type`(默认 month)、custom 起止 | `total_recharge_amount`、`recharge_user_count`、`total_recharge_count`、`rankings[]`（+ `*_yuan`） | §13 会员充值排行 |
| `manager.health` | — | 无 | 健康探针，**system_only，LLM 不可调** | §8 健康检查 |

### 8.2 goods.*（商品 / 库存）

| 工具 | 意图 | 入参 | 业务内层关键字段 | API.md 章节 |
| --- | --- | --- | --- | --- |
| `goods.categories` | inventory_query | 无 | 数组：`id`、`name`、`sort`、`parent_id`、`type_id` … | §1 获取商品分类 |
| `goods.list` | inventory_query | `category_id`(必填,0=全部)、`area_id`、`level_id` | 数组：`id`、`goods_name`、`is_hote`、`is_recomme`、`sale_price`(**已转元字符串**)、`price_info[]`、`goods_infos[]` … | §3 获取商品列表 |
| `goods.stock` | inventory_query | `goods_id`(必填,整数)、`type_id`、`warehouse_id` | `goods_id`、`goods_name`、`total_inventory_num`、`warehouse_stocks[]`(`warehouse_id`,`inventory_num`) | §2 获取商品库存 |
| `goods.stock_by_name` | inventory_query | `goods_name`(必填,模糊匹配) | 同 `goods.stock`，额外注入 `goods_name`、`matched_count`、`matched_alternatives[]`（>1 个匹配时）。无匹配时返回 `{code:404, data:null}` | §2（叠加注入字段） |

### 8.3 order.*（订单，只读 / 试算）

| 工具 | 意图 | 入参 | 业务内层关键字段 | API.md 章节 |
| --- | --- | --- | --- | --- |
| `order.list` | order_query | `limit`(默认10,最大50)、`order_status`(1未完成/2已完成/3已取消) | **裸数组**，单项 `order_code`、`order_status`、`goods[]`、`packages[]`、`*_price`/`pay_amount`(**已转元字符串**) | §5 查询订单列表 |
| `order.detail` | order_query | `order_code`(必填) | 单订单详情：商品明细、支付方式、操作员等（金额已转元字符串） | §6 查询订单详情 |
| `order.calc_price` | order_query | `goods[]`(`{goods_id,count}`)、`packages[]`、`level_id`、`area_id` | `goods_details[]`、`packages[]`、`original_total_price`、`total_discount`、`total_price`（金额已转元字符串） | §4 计算订单价格 |

> `order.create`（#7 下单）**故意不注册**，LLM 无法触发写操作。

### 8.4 knowledge.retrieve（知识库）

| 工具 | 意图 | 入参 | 返回（**无信封**） |
| --- | --- | --- | --- |
| `knowledge.retrieve` | knowledge | `query`(必填) | `{ chunks: [{content, score, source}], total }`，按 `score` 降序。`score < 0.3` 时 skill 侧会兜底拒答 |

### 8.5 config.*（配置修改，P2，**全部停用**）

`config_modify` 意图下的 5 个写工具（`config.set_goods_price`、`config.set_goods_status`、`config.set_member_level_threshold`、`config.set_billing_period`、`config.set_area_rate`）当前均抛 `BusinessError`（未实现）。前端可据此提示「暂不支持改配置」。

---

## 9. 意图分类（`intent` 取值）

`apps/bot8p/config.py` 的 `INTENT_CATEGORIES`：

| intent | 含义 |
| --- | --- |
| `shift_report` | 当班概况 / 交班汇总 |
| `revenue_query` | 营收报表（日/周/月） |
| `member_query` | 会员统计（等级分布 / 充值排行） |
| `inventory_query` | 商品 / 库存 / 规格 |
| `order_query` | 订单查询 / 试算 |
| `insight_query` | 经营洞察（环比 / 同比 / 占比 / 趋势） |
| `knowledge` | 业务规则知识问答（默认兜底意图） |
| `config_modify` | 配置修改（危险意图，需二次确认，当前工具停用） |
| `chitchat` | 闲聊兜底（reply 截断 60 字） |

---

## 10. Fast-path 直达（绕过 LLM）

部分超高频问法命中关键词后**绕过 router/LLM 直接调工具**（延迟 < 1s，不含上游耗时），数据形态与正常路径一致。命中标记：`intent` 事件带 `fast_path:true`，`done` 事件带 `fast_path:true`。

来源：`apps/bot8p/skills/*/fast_paths.json`。命中即直达的工具白名单（`fast_path.FAST_PATH_SYSTEM_TOOLS`）：`manager.revenue`、`manager.overview`、`manager.shift`、`goods.stock`、`goods.stock_by_name`。规则节选：

| 关键词（示例） | 工具 | args |
| --- | --- | --- |
| 今天营收 / 今日收入 / 今天卖了多少 | `manager.revenue` | `{range_type:"today"}` |
| 本周收入 / 这周营收 | `manager.revenue` | `{range_type:"week"}` |
| 本月收入 / 月营业额 | `manager.revenue` | `{range_type:"month"}` |
| 上座率 / 空位 / 还有几台 / 实时概况 | `manager.overview` | `{}` |
| 交班 / 当班总结 / 本班次 | `manager.shift` | `{}` |
| 商品分类 / 卖什么商品 | `goods.categories` | `{}` |
| 热销商品 / 商品列表 | `goods.list` | `{category_id:0}` |
| 可乐还有多少 / 可乐库存 | `goods.stock_by_name` | `{goods_name:"可乐"}` |
| 会员多少人 / 会员等级分布 | `manager.member_levels` | `{}` |
| 充值排行 / 谁充得最多 | `manager.recharge_rank` | `{limit:10, range_type:"month"}` |
| 最近订单 / 订单流水 | `order.list` | `{limit:10}` |
| 未完成订单 / 未付款 | `order.list` | `{limit:20, order_status:1}` |
| 怎么续费 / 退款政策 / 夜场计价 | `knowledge.retrieve` | `{query:"$msg"}`（`$msg`=用户原句） |

> 纠正语气（"不是…我是问…"）或多意图（"再…顺便…"）的句子会**跳过** fast_path，交回 LLM 处理。

---

## 11. 对接要点速查（常见坑）

1. **要数据走 stream**：`/api/chat` 不回工具数据，widget 只能从 `/api/chat/stream` 的 `tool_call_result` 取。
2. **双层信封**：manager/order/goods 的业务字段在 `frame.data.data.data`；knowledge 在 `frame.data.data`（见 §4.1）。
3. **金额两套规则**：manager 是「分 + `*_yuan` 元字符串」并存；goods/order 是「原地替换成元字符串」，拿不到原始分（见 §4.2）。
4. **身份不可前端伪造**：operator 取自鉴权头；`user_id` 仅作展示名；门店 `site_id` 由服务端部署 env 决定，前端无法切店。
5. **错误不抛 HTTP 码**：`/api/chat` 业务错误仍返回 200，差异在 `reply`；stream 用 `done.error` + 先行 `intent:error` 表达。
6. **config_modify 工具停用**：相关问法会被业务错误兜底。
7. **session 续传**：透传上一轮回包的 `session_id`，才能延续多轮澄清。

---

## 12. `GET /api/alerts`（告警 feed，只读）

读取该 operator scope 内的主动告警事件，供前端「告警 feed」轮询渲染。**只读**——读 `bot8p_alert_events` 表，不触碰 U4 推送通道。

### Query 参数

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `store_id` | `string` | 否 | 指定门店；不传则查 scope 内全部店。带该参数时受 §2 的 `403 forbidden` 越权校验约束 |
| `since` | `string` | 否 | ISO8601 时间戳；只返回 `triggered_at` 晚于此值的告警（增量轮询用） |
| `limit` | `int` | 否 | 返回条数上限，默认 `50`，上限 `200`（超过按 200 截断） |

### 请求头

同 §2：

```http
Authorization: Bearer <operator_token>
X-Operator-Id: <operator_id>
```

### 限流

**独立限流桶**，与聊天分桶互不影响：`RATE_LIMIT_READ` 默认 **120 次 / 60 秒**（聊天为 `RATE_LIMIT_CHAT` 30/min）。超限同样返回 `429`。

### 响应体

```json
{
  "success": true,
  "data": [
    {
      "alert_id": "...",
      "store_id": "...",
      "rule_type": "device_offline|revenue_drop|occupancy_anomaly|storm_aggregated",
      "severity": "warning",
      "title": "...",
      "body": "...",
      "triggered_at": "ISO8601",
      "push_status": "pending|sent|failed",
      "deeplink": "/... | null"
    }
  ],
  "error": null,
  "meta": { "count": 1, "limit": 50, "truncated": false }
}
```

| 字段 | 说明 |
| --- | --- |
| `data[].alert_id` | 告警事件唯一 ID |
| `data[].store_id` | 所属门店 |
| `data[].rule_type` | 告警规则类型：`device_offline` / `revenue_drop` / `occupancy_anomaly` / `storm_aggregated`（风暴聚合） |
| `data[].severity` | 严重度（如 `warning`） |
| `data[].title` / `body` | 标题 / 正文，**出口已脱敏**（PII） |
| `data[].triggered_at` | 触发时间（ISO8601） |
| `data[].push_status` | 推送状态，只返回 `pending` / `sent` / `failed`（`deduped` / `aggregated` 子事件不返回） |
| `data[].deeplink` | 跳转链接，**可为 `null`** |
| `meta.count` | 本次返回条数 |
| `meta.limit` | 生效的 limit |
| `meta.truncated` | 是否因 limit 截断 |

### 注意事项

- **只读**：读 `bot8p_alert_events`，不动 U4 推送通道。
- `push_status` 只返回 `pending` / `sent` / `failed`；`deduped` / `aggregated` 的子事件不出现在 feed 中。
- `title` / `body` 出口已脱敏；`deeplink` 可为 `null`，前端需判空。
- 错误：`since` 非法 → `400 {"error": "invalid_since"}`；DB 不可用 → `500 {"error": "alerts_unavailable"}`。
