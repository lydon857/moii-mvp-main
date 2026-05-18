# bot8p M1-M4 任务拆解 v1.0

> **拆解日期**：2026-05-15（紧凑版 2026-05-18 落仓库 + rd 同步）
> **作者**：邓晖 / Claude（v1.1 唐超修订 — 删 M1 E2E 套件）
> **范围**：bot8p M1（基础查询收尾）/ M2（主动告警）/ M3（单店画像）/ M4（单店建议）
> **节奏前提**：AI 辅助开发 throughput 3x（`bot8p_平台化方案_v1.0_2026-05-12.md §10`）+ 唐超主开发
> **绑定**：作为 `工作计划/2026-05_bot8p执行清单.md` 的 PR 级拆解锚点
>
> **rd 同步状态（2026-05-18 v2，避周末重排）**：
> | 任务 | rd task # | deadline |
> |---|---|---|
> | M1-T1 店长账号体系 v0 | #482 | 5/20（周三）|
> | M1-T2 iframe + SSO | #483 | 5/21（周四）|
> | M1-T3 token-level streaming | #484 | 5/21（周四）|
> | M3-T0 抽 core/fact_store | #485 | 5/22（周五）|
> | F7 独立 bot8p 库（前置） | #492 | 5/22（周五）|
> | M3-T1 shop_facts 三表 schema | **#451** | 5/25（周一）|
> | M2-T1 告警骨架+设备离线 | #488 | 5/25（周一）|
> | M3-T2 反哺机制 | #486 | 5/26（周二）|
> | M3-T3 shop_kpi_daily 入库 | #487 | 5/26（周二）|
> | M3-T4 shop_profile + Bot8pState 注入 | **#450** | 5/27（周三）|
> | M4-T1 coaching skill 骨架 | #490 | 5/27（周三）|
> | M2-T2 营收/上座异常 | #489 | 5/28（周四）|
> | M4-T2 多方案推荐 | #491 | 5/28（周四）|
> | M2-T3 推送通道+去重 | **#448** | 5/29（周五）|
> | M4-T3 反馈闭环+instinct v0 | **#449** | 5/29（周五）|
>
> **节奏前提**：唐超周六周日不派任务；每工作日 ≤ 2 PR 合并。

---

## 1. 总览

### 1.1 紧凑版时间线（5/18 周一起，避周末，10 工作日 15 PR）

```
5/18 周一 ─── 启动 M1-T1 #482 + F7 #492（无 deadline 任务，开工日）
5/19 周二 ─── 推进
5/20 周三 ─── #482 M1-T1
5/21 周四 ─── #483 M1-T2     + #484 M1-T3
5/22 周五 ─── #485 M3-T0     + #492 F7

5/23-24    ⏸ 周末（不派任务）

5/25 周一 ─── #451 M3-T1     + #488 M2-T1
5/26 周二 ─── #486 M3-T2     + #487 M3-T3
5/27 周三 ─── #450 M3-T4     + #490 M4-T1
5/28 周四 ─── #489 M2-T2     + #491 M4-T2
5/29 周五 ─── #448 M2-T3     + #449 M4-T3

5/30-31    集成测 #452 / 灰度 #453 / 演练 #454 → 5/31 demo
```

### 1.2 承载量 flag

- **10 工作日 15 PR + 3 个集成 task = 18 task 在 5/29 前**（避周末）
- 每工作日合 1-2 PR；除 5/20 单 PR 外，**5/21 起每天 2 PR**
- 按 AI 辅助 3x 节奏 ≈ 0.5d/PR，理论可行但零 buffer
- 任一 PR review 卡 1 天 → 后续多米诺
- 最危险节点：5/22 周五（F7 + M3-T0 同日合，F7 没合 M3-T0 没法合）；5/29 周五（M2-T3 + M4-T3 都依赖前面全链）

### 1.3 行数预算调整（v1.1.1 紧凑版）

原 v1.0/v1.1 多 PR 下界 < 1000 触发 void 风险。紧凑版调整：

| PR | 原行数估 | 调整后 |
|---|---|---|
| M1-T1 | 800-1100 | **1000-1300** |
| M1-T3 | 700-900 | **1000-1300** |
| M3-T0 | 800-1100 | **1000-1300** |
| M3-T3 | 900-1200 | **1000-1300** |
| M3-T4 | 800-1100 | **1000-1300** |
| M2-T2 | 900-1200 | **1000-1300** |
| M2-T3 | 800-1100 | **1000-1300** |
| M4-T3 | 900-1200 | **1000-1300** |

写紧了易踩 void；写宽了 ≤1500 可控。

---

---

## 2. M1 基础查询 — 收尾 + 验收（3 PR）

> **状态**：9 skill 业务侧已实现 80%，本期补 3 项收尾（账号体系 / 嵌入形态 / 真 streaming）。  
> **时间窗口**：5/19 – 5/21（紧凑版，跟 5/31 demo 节奏对齐）。

### M1-T1：店长账号体系 v0（独立于顾客 paper_id）

**Scope**：

- 新建表 `bot8p_operators(id, operator_id, name, store_id, role, token_hash, opt_in_flags, created_at, updated_at)`
- bot8p lifespan `_ensure_operators_table()` 幂等建表
- 改造 `apps/bot8p/main.py` token 鉴权：`BOT8P_API_TOKEN` → 查 `operators.token_hash` → 注入 `operator_id` + `store_id` 到 request scope
- `audit.py` 的 `operator_id` 改用查得的真实 operator（替代当前从 token 直传）
- 多店场景：单 token 可绑多 `store_id`，请求带 `?store_id=...` 切换
- 单测 + 集成测

**关键文件**：
- `postgres-init/04-create-bot8p-operators.sql`
- `apps/bot8p/auth_operator.py`（新）
- `apps/bot8p/main.py`（鉴权中间件改造）
- `apps/bot8p/audit.py`（operator_id 来源改）
- `langgraph-server/tests/test_bot8p_operators.py`

**行数估**：800–1100  
**依赖**：Phase 3.3 已合  
**验收**：未授权 token → 401；越权访问其他 store → 403；audit_log.operator_id 100% 来自 operators 表

---

### M1-T2：后台 iframe 嵌入骨架 + SSO 桥接

**Scope**：
- `bot8p_frontend/` 进 git（最小 React + Vite + SSE 客户端骨架，剥离非必需依赖）
- nginx 配置 iframe 安全头：`X-Frame-Options: SAMEORIGIN` 改 CSP `frame-ancestors`（白名单 8 圈管理后台域名）
- `apps/bot8p/main.py` 新增 `POST /api/sso/exchange`：管理后台 JWT → bot8p 短期 token（5min TTL）
- docker-compose 解开 `bot8p-frontend` service 注释
- e2e：iframe 内嵌 → SSO 换 token → 走 `/api/chat/stream`

**关键文件**：
- `bot8p_frontend/`（约 600 行：App.tsx / ChatStream.tsx / SSEClient.ts / vite.config + nginx.conf）
- `apps/bot8p/sso.py`（新）
- `apps/bot8p/main.py`（路由挂载）
- `nginx/bot8p-frontend.conf`
- `docker-compose.yaml`（解注释 bot8p-frontend service）
- `langgraph-server/tests/test_bot8p_sso.py`

**行数估**：1200–1500（前端骨架约 600 行 + 后端 SSO 约 300 行 + 配置 200 + 测试 300）  
**依赖**：M1-T1（operator 鉴权）  
**验收**：管理后台 iframe 加载 bot8p；SSO 换 token 成功率 100%；CSP 拒绝非白名单父域

---

### M1-T3：token-level streaming（stream_queue 接 ReAct loop）

**Scope**：
- 当前 SSE 实现是"先合成完整回复 → 逐字 yield"（见 [bot8p_测试_phase3.2.md:432](langgraph-server/docs/bot8p_测试_phase3.2.md#L432)），改为真 LLM token-level streaming
- `engine/nodes/responder.py` 或 `apps/bot8p/main.py::api_chat_stream` 接 `stream_queue: asyncio.Queue`
- LLM provider（DeepSeek / Ollama）启用 `stream=True`，token → queue → SSE event
- ReAct loop 工具调用阶段仍同步等待，工具结果到位后继续 token-stream
- 单测 + 性能基准（首 token 延迟 / 字符 / 秒）

**关键文件**：
- `engine/nodes/responder.py`（stream_queue 接入）
- `core/llm.py`（stream=True 适配）
- `apps/bot8p/main.py::api_chat_stream`（SSE event 改造）
- `langgraph-server/tests/test_bot8p_streaming.py`

**行数估**：700–900  
**依赖**：M1-T1（基础鉴权已就绪）  
**验收**：首 token 延迟 ≤ 800ms（DeepSeek）/ ≤ 1500ms（Ollama 7B）；与 P95 同步接口端到端时延差 ≤ 5%

---

## 3. M3 单店画像 — 核心基建（5 PR）

> **状态**：待建；M4 强依赖。  
> **时间窗口**：5/22 – 5/26（紧凑版）；邓晖 schema review SLA ≤ 24h。  
> **前置硬条件**：F7（独立 `bot8p` 库）必须先合（**唐超** 5/20-5/22 单独 PR，紧凑版前置）。

### M3-T0：抽 `core/fact_store.py`（前置基础）

**Scope**：
- 把 `memory/memory_writer._upsert_fact` 的"UPSERT + array merge + confidence 累积 + log 落库 + expire 计算"机制部分抽出
- 参数化：`table_name` / `unique_key_columns: list[str]` / `log_table` / `value_columns`
- `memory/memory_writer.py` 改用 `core/fact_store.py`（保持 memory_facts 行为字节级一致 — diff 验证）
- 不引入 bot8p 路径，纯重构
- 完整回归单测

**关键文件**：
- `core/fact_store.py`（新，约 400 行）
- `memory/memory_writer.py`（改 import，砍约 200 行）
- `langgraph-server/tests/test_fact_store.py`
- `langgraph-server/tests/test_memory_writer.py`（回归确认行为不变）

**行数估**：800–1100  
**依赖**：F7 独立库已合  
**验收**：memory_facts 回归测试 100% 绿；fact_store 单测覆盖 ≥ 90%；diff 不引入业务字段

---

### M3-T1：shop_facts 三表 schema + shop_writer + 基础读工具

**Scope**：
- 新建 SQL：`shop_facts` / `shop_episodes` / `shop_kpi_daily` 三表（参 §4.4 设计）
- bot8p lifespan `_ensure_shop_tables()` 幂等建表
- `apps/bot8p/memory/shop_keys.py`（类比 [memory_keys.py](langgraph-server/memory/memory_keys.py)，店长侧 enum：`machine_count` / `risk_appetite` / `preferred_metric` / `ai_trust_level` / `focus_zone` / `business_years` / `city` / `size_tag` …）
- `apps/bot8p/memory/shop_writer.py`：`save_shop_facts()` / `save_episode()`（用 M3-T0 的 fact_store）
- `apps/bot8p/tools/shop.py`：`shop.get`（读 shop_facts）/ `shop.list_episodes`（最近 N 条）
- 单测

**关键文件**：
- `postgres-init/04-create-bot8p-shop.sql`
- `apps/bot8p/memory/__init__.py`
- `apps/bot8p/memory/shop_keys.py`
- `apps/bot8p/memory/shop_writer.py`
- `apps/bot8p/tools/shop.py`
- `langgraph-server/tests/test_shop_writer.py` / `test_shop_keys.py` / `test_shop_tool.py`

**行数估**：1300–1500  
**依赖**：M3-T0（fact_store）+ F7（独立库）  
**验收**：三表建表幂等；shop.get 工具回归用例全过；shop_writer 跨进程并发 UPSERT 不丢

---

### M3-T2：shop_facts 反哺机制（路由日志 + episodes 统计 + 隐式反馈）

**Scope**：参 §4.4 学习机制表 4 行：
- 路由日志统计 → `owner_persona.preferred_metric`（router 后置钩子，按 operator + intent 累计 7d 滚动）
- `audit.py` 钩子从 `config_modify` 落 `shop_episodes`（`action_type=config_change` / `action_details={...}` / `outcome=null` 待回填）
- episodes 表统计 → `shop_decision_style.risk_appetite`（保守 / 中性 / 激进，按调价幅度 / 频次打分）
- aggregator 钩子记 AI 建议接受/拒绝 → `owner_persona.ai_trust_level`（M4 反馈通道兼容）
- 配置修改记录 → `shop_focus_zone`（按 area 编辑频次）

**关键文件**：
- `apps/bot8p/memory/reflect.py`（反哺统计 job，新）
- `engine/nodes/router.py`（后置钩子，bot8p-aware）
- `apps/bot8p/audit.py`(落 episode 路径)
- `engine/nodes/aggregator.py`（反馈钩子）
- `langgraph-server/tests/test_shop_reflect.py`

**行数估**：1100–1400  
**依赖**：M3-T1  
**验收**：连续跑 100 轮 mock 对话后，4 个反哺字段均有非空写入；反哺 job 单轮 ≤ 200ms

---

### M3-T3：shop_kpi_daily 入库管道（U2 mock-first + 历史回填）

**Scope**：
- `apps/bot8p/upstream/kpi_client.py`：U2 `GET /api/kpi/daily?date_range=N` 客户端，**mock-first**（local fixture 返回 30 天 KPI）
- env `BOT8P_U2_MODE=mock|real` 切换
- `apps/bot8p/instinct/kpi_sync.py`：异步定时 job（每日 02:00 拉昨日 KPI 入 `shop_kpi_daily`）
- `scripts/backfill_shop_kpi.py`：历史 KPI 一次性回填脚本（接 U2 real 时用）
- 单测 + 集成测（mock 模式）

**关键文件**：
- `apps/bot8p/upstream/__init__.py`
- `apps/bot8p/upstream/kpi_client.py`
- `apps/bot8p/upstream/mock_fixtures/kpi_daily.json`
- `apps/bot8p/instinct/__init__.py`
- `apps/bot8p/instinct/kpi_sync.py`
- `scripts/backfill_shop_kpi.py`
- `langgraph-server/tests/test_kpi_sync.py`

**行数估**：900–1200  
**依赖**：M3-T1  
**验收**：mock 模式下 30 天 KPI 完整入库；定时 job 失败自动重试 3 次；BOT8P_U2_MODE 切换零代码改动  
**Follow-up**：U2 真接口交付后新建 PR 切 real（预估 200-400 行，独立 PR 不计入 M3 行数）

---

### M3-T4：shop_profile_generator + Bot8pState 注入

**Scope**：
- `apps/bot8p/memory/shop_profile_generator.py`：类比 [profile_generator.py](langgraph-server/memory/profile_generator.py)，把 shop_facts → NL 摘要 + 结构化 dict
- `apps/bot8p/nodes/intake.py`（bot8p 专属 intake，配合 F3 节点注入框架）：从 shop_facts 读 → 装进 `Bot8pState.shop_facts` 字段（[state.py:119](langgraph-server/core/state.py#L119) 已预留）
- prompt 注入：bot8p 的 system prompt 含 `{shop_profile_summary}`
- 单测 + 集成测：模拟"老板偏好利润"画像下，router 优先选 profit 维度回答

**关键文件**：
- `apps/bot8p/memory/shop_profile_generator.py`
- `apps/bot8p/nodes/__init__.py`
- `apps/bot8p/nodes/intake.py`（首次落地，配合 F4 计划）
- `apps/bot8p/prompts/system.md`（加 shop_profile_summary 占位符）
- `engine/graph.py`（set_intake_node 注入点验证）
- `langgraph-server/tests/test_shop_profile.py`

**行数估**：800–1100  
**依赖**：M3-T1 + M3-T2（要有反哺数据可生成摘要）  
**验收**：shop_profile_summary 生成 ≤ 500ms；摘要含 4 类字段；intake 注入后 prompt token 增量 ≤ 200

---

## 4. M2 主动告警 — Mock-first（3 PR）

> **状态**：待建；6 月新建。  
> **时间窗口**：5/23 – 5/28（紧凑版），M2-T1 跟 M3 并行，M2-T2 等 M3-T3。  
> **U1/U3/U4 策略**：全部 mock-first，6/30 后真接口交付各自 follow-up PR 切换。

### M2-T1：告警引擎骨架 + 调度框架 + 设备离线告警（U1 mock）

**Scope**：
- `apps/bot8p/alert/alert_engine.py`：异步调度框架（asyncio + APScheduler 二选一，cron 表达式驱动）
- `apps/bot8p/alert/rules/base.py`：规则基类（`check()` / `should_fire()` / `format_message()` 接口）
- `apps/bot8p/alert/rules/device_offline.py`：设备 30min 无心跳触发
- `apps/bot8p/upstream/device_client.py`：U1 `GET /api/devices/realtime` mock（fixture 含 120 台机器，20% 随机离线）
- `apps/bot8p/alert/store.py`：`alert_log` 表 + 落库（status: pending/sent/suppressed/acked）
- 单测 + 集成测

**关键文件**：
- `apps/bot8p/alert/__init__.py`
- `apps/bot8p/alert/alert_engine.py`
- `apps/bot8p/alert/rules/base.py`
- `apps/bot8p/alert/rules/device_offline.py`
- `apps/bot8p/upstream/device_client.py`
- `apps/bot8p/upstream/mock_fixtures/devices_realtime.json`
- `apps/bot8p/alert/store.py`
- `postgres-init/05-create-bot8p-alert.sql`
- `langgraph-server/tests/test_alert_device.py`

**行数估**：1200–1500  
**依赖**：F7 独立库  
**验收**：mock 模式跑 1h 调度，离线机器 100% 触发告警；调度器 CPU 占用 ≤ 5%；store 表无重复写

---

### M2-T2：营收骤降 + 上座率异常 + U3 阈值配置（mock）

**Scope**：
- `apps/bot8p/alert/rules/revenue_drop.py`：今日 vs 上周同日同时段，跌幅 ≥ 阈值
- `apps/bot8p/alert/rules/occupancy_anomaly.py`：当前上座率 vs 历史同 hour 均值 + 标准差
- `apps/bot8p/upstream/threshold_client.py`：U3 `GET /api/anomaly/threshold` mock（fixture：revenue_drop=15%, occupancy_zscore=2.0）
- 阈值热加载（Redis 缓存 + 5min TTL，配置改动无需重启）
- 单测 + 集成测

**关键文件**：
- `apps/bot8p/alert/rules/revenue_drop.py`
- `apps/bot8p/alert/rules/occupancy_anomaly.py`
- `apps/bot8p/upstream/threshold_client.py`
- `apps/bot8p/upstream/mock_fixtures/anomaly_threshold.json`
- `apps/bot8p/alert/threshold_cache.py`
- `langgraph-server/tests/test_alert_revenue.py` / `test_alert_occupancy.py`

**行数估**：900–1200  
**依赖**：M2-T1 + M3-T3（kpi_daily 数据源）  
**验收**：构造 -20% 营收 mock 数据 → 触发；构造 z=2.5 上座率 mock → 触发；阈值热加载 ≤ 5min 生效

---

### M2-T3：推送通道（U4 mock）+ 去重 + 告警审计 + opt-in

**Scope**：
- `apps/bot8p/alert/notifier.py`：U4 `POST /api/notification/push` mock-first（写日志 + 落 `alert_audit_log` 模拟"已推送"）
- 去重：同 `(shop_id, rule_id, fingerprint)` 在 N 分钟内只推一次（Redis key TTL）
- 老板 opt-in：`bot8p_operators.opt_in_flags`（M1-T1 落地的字段）含 `device_alert / revenue_alert / occupancy_alert`，关闭则规则不触发
- 单测 + 集成测：构造连续 5 次触发 → 实际只推 1 次

**关键文件**：
- `apps/bot8p/alert/notifier.py`
- `apps/bot8p/alert/dedup.py`
- `apps/bot8p/upstream/notification_client.py`
- `apps/bot8p/upstream/mock_fixtures/notification.py`
- `langgraph-server/tests/test_alert_notifier.py` / `test_alert_dedup.py` / `test_alert_optin.py`

**行数估**：800–1100  
**依赖**：M2-T1 + M2-T2 + M1-T1（opt_in_flags）  
**验收**：去重命中率 ≥ 80%（构造重复触发场景）；关闭 opt-in 后该规则零推送；alert_audit_log 落库完整

---

## 5. M4 单店建议 — 强依赖 M3 + M2（3 PR）

> **状态**：待建；强依赖 M3-T3/T4 + M2-T3。  
> **时间窗口**：5/27 – 5/29（紧凑版，跟 M3-T2 反哺数据 + #449 deadline 对齐）。

### M4-T1：coaching skill 骨架 + KPI 时序分析

**Scope**：
- `apps/bot8p/skills/coaching/{skill.md, fast_paths.json, tools.json, prompts/}`
- `apps/bot8p/coaching/kpi_analyzer.py`：同比/环比 / 7d-MA 趋势 / 谷底识别 / 周内异常日
- 读 `shop_kpi_daily`（M3-T3 产物），输出 `KPIInsight(metric, period, trend, anomaly_score, narrative)`
- skill 接入 router（intent=`coaching`）
- 单测 + 集成测

**关键文件**：
- `apps/bot8p/skills/coaching/skill.md` / `fast_paths.json` / `tools.json`
- `apps/bot8p/coaching/__init__.py`
- `apps/bot8p/coaching/kpi_analyzer.py`
- `apps/bot8p/tools/coaching.py`（`coaching.analyze_kpi` 工具）
- `apps/bot8p/prompts/router.md`（加 coaching 路由提示）
- `langgraph-server/tests/test_coaching_kpi.py`

**行数估**：1000–1300  
**依赖**：M3-T3  
**验收**：问"周三生意差"能正确定位为周内谷底 + 输出 narrative；KPI 分析单点 ≤ 300ms

---

### M4-T2：多方案推荐（基于 episodes 历史 + 简单规则引擎）

**Scope**：
- `apps/bot8p/coaching/recommend.py`：
  - 拉取本店相似 episodes（按 KPI context 匹配）+ outcome 排序
  - 规则引擎：3 类候选动作（促销 / 价格 / 合作引流）打分
  - 输出 `Top-3` 方案 + ROI 估算 + 风险等级
- prompt 注入"3 个可选动作"模式（参 §三场景 C 范例）
- 跨表 join：`shop_kpi_daily` + `shop_episodes` + `shop_decision_style.risk_appetite`
- 单测（构造历史 episodes → 验证推荐排序符合风险偏好）

**关键文件**：
- `apps/bot8p/coaching/recommend.py`
- `apps/bot8p/coaching/rules/promo.py` / `pricing.py` / `partnership.py`
- `apps/bot8p/tools/coaching.py`（追加 `coaching.recommend` 工具）
- `apps/bot8p/skills/coaching/prompts/recommend.md`
- `langgraph-server/tests/test_coaching_recommend.py`

**行数估**：1200–1500  
**依赖**：M4-T1 + M3-T1（episodes）+ M3-T2（risk_appetite）  
**验收**：保守画像 → Top-1 是低风险动作；激进画像 → Top-1 是高 ROI 动作；推荐生成 ≤ 1.5s

---

### M4-T3：建议反馈闭环 + instinct v0（为 L4-B 铺底）

**Scope**：
- 老板对 AI 建议的"接受 / 修改 / 拒绝"反馈采集（前端按钮 → API → 落 `shop_episodes` 关联 outcome）
- `apps/bot8p/instinct/instinct_collector.py`：从 episode + outcome 抽 `instinct = (action, context_embedding, outcome_score, confidence)`
- `instincts` 表（新）：`shop_id × instinct_id × action_type × context_embedding × outcome × confidence × created_at`
- 反馈 → `owner_persona.ai_trust_level` 累积
- 简单 dashboard API：`GET /api/coaching/stats` 返回近 30d 建议数 / 接受率 / 平均 ROI
- 单测

**关键文件**：
- `apps/bot8p/instinct/instinct_collector.py`
- `apps/bot8p/instinct/__init__.py`（扩展 M3-T3 同目录）
- `apps/bot8p/coaching/feedback.py`（反馈采集 API）
- `apps/bot8p/main.py`（挂载 /api/coaching/feedback + /stats）
- `postgres-init/06-create-bot8p-instinct.sql`
- `langgraph-server/tests/test_coaching_feedback.py` / `test_instinct_collector.py`

**行数估**：900–1200  
**依赖**：M4-T2 + M2-T3（推送通道复用为反馈通知）  
**验收**：建议接受/拒绝 100% 入库；trust_level 随接受率变化；instincts 表为 L4-B PoC 提供 ≥ 30 条样本

---

## 6. U 接口 Mock-first 策略与切真口径

> 参 [平台化方案 §13.6.4 平行开发策略](../../plans/current/bot8p_平台化方案_v1.0_2026-05-12.md#L534)。

### 6.1 Mock 客户端统一约定

所有 `apps/bot8p/upstream/*_client.py` 遵守：
- env `BOT8P_<U>_MODE=mock|real` 切换（默认 mock）
- `mock` 模式 → 读 `apps/bot8p/upstream/mock_fixtures/*.json`
- `real` 模式 → 走 `auth_request`（[apps/bot8p/tools/auth.py](langgraph-server/apps/bot8p/tools/auth.py)）
- Fixture 必须含至少 3 个边界用例（正常 / 部分缺失 / 异常）
- 单元测试用 mock；集成测试 mock + real（real 跳过条件：`@pytest.mark.skipif(not has_real_endpoint())`）

### 6.2 切真接口的 follow-up PR 口径

每个 U 接口真接口落地后，**独立 PR ≤ 400 行**，仅含：
- `*_client.py` 的 real 分支实现
- mock_fixtures 标 `# kept for tests`
- 真接口契约测试 + 回归测试
- env default 翻转为 real

不计入 M2/M3 原 PR 行数预算。

### 6.3 U 接口与 PR 映射

| U    | 接口                     | mock-first PR | real 切换 follow-up |
| ---- | ------------------------ | ------------- | ------------------- |
| U1   | `/api/devices/realtime`  | M2-T1         | 6/30 后独立 PR      |
| U2   | `/api/kpi/daily`         | M3-T3         | 同上                |
| U3   | `/api/anomaly/threshold` | M2-T2         | 同上                |
| U4   | `/api/notification/push` | M2-T3         | 同上                |

---

## 7. 验收 / 风险 / 回滚

### 7.1 模块级验收

| 模块 | 验收项                                                       | 责任人                 |
| ---- | ------------------------------------------------------------ | ---------------------- |
| M1   | iframe 嵌入 demo + 首 token ≤ 800ms + 店长账号越权防护       | 唐超主写 / 邓晖 review |
| M3   | 三表数据完整 + shop_profile 注入 prompt 后回答 5 个画像感知问题 | 唐超                   |
| M2   | mock 模式连续跑 24h，3 类告警去重命中率 ≥ 80% + opt-in 关停验证 | 唐超                   |
| M4   | 构造 10 个咨询场景，Top-3 推荐合理性人评 ≥ 80% + 反馈闭环零丢失 | 唐超 + 肖仕华业务侧    |

### 7.2 关键风险

| 风险                 | 影响                              | 缓解                                              |
| -------------------- | --------------------------------- | ------------------------------------------------- |
| F7 独立 bot8p 库延期 | M3 全部 PR 阻塞                   | 唐超锁 5/20-22 单独 PR；M1 同步并行不阻塞         |
| U2 真接口 6/30 不出  | M3-T3 + M4-T1 都跑 mock 数据 demo | 提前与侯惠婕 5/22 对齐 PRD；mock-first 已规避阻塞 |
| 1500 行硬上限被破    | 单 PR review 超时                 | 任何 PR ≥ 1300 行触发自检，必要时再拆             |
| AI 辅助 3x 节奏失真  | 整体延期 1-2 月                   | 每周固定 schema review 时段；M1/M3/M2 并行最大化  |

### 7.3 单 PR 回滚预案

- 所有 PR `git revert <merge-commit>` 一次性退回
- DB schema 变更仅"加表 + 加列"，无 ALTER COLUMN / DROP；revert 不影响数据
- mock fixture 文件保留（即使 real 切真后仍用于测试）

---

## 8. 文档版本

| 日期       | 版本 | 变更                                                         | 作者          |
| ---------- | ---- | ------------------------------------------------------------ | ------------- |
| 2026-05-15 | v1.0 | 初版 — M1-M4 拆 15 PR，行数预算 ≤ 1500，Mock-first 策略锁定  | 邓晖 / Claude |
| 2026-05-16 | v1.1 | 删除 M1-T1（E2E 套件），M1 PR 数减至 3，总 PR 14，总行数约 15100；调整依赖关系 | 唐超 / Claude |

---

> **下一步**：5/16 拉唐超 review，根据反馈调整 PR 顺序 / 行数预算 / Mock fixture 范围；review 通过后入 git，作为 `工作计划/2026-05_bot8p执行清单.md` 的拆解锚点。
