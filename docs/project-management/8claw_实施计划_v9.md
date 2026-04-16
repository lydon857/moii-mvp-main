# 8Claw v9 实施计划

> **⚠️ 2026-04-16 更新**：QQ 机器人相关能力（聊天 / 降级 guidance / 语音消息 / 升级外发通知）**全部暂缓**（见 memory `project_qq_bot_deferred.md`）。HTTP 语音路径主场景改为桌宠点按麦 / 批量 TTS 预生成 / 运维探针；升级通知改 DB-only（`escalate_events` 表 + 管理后台展示）。文中 QQ 相关段落仅作历史参考。
>
> 基于 langgraph-server v8.1 现状，覆盖四个阶段的完整演进路线
> 团队规模：2-3 人，前后端可并行
> 最后更新：2026-04-03（记忆系统三轮 review 修正后修订）

---

## 现状摘要

| 模块 | 状态 | 说明 |
|------|------|------|
| Skill 体系 | ✅ 完成 | skill_loader 完整实现（含热更新、校验、preload），5 个 skill 目录配置齐全，base.py 纯执行引擎，旧 agent 文件已删除，dispatcher 文案已外部化至 _system/responses.json |
| 图流水线 | ✅ 完成 | intake → router → dispatcher → aggregator 链路通畅 |
| 工具注册 | ✅ 完成 | tools/registry.py 装饰器模式，缓存 + 重试 + 幂等 |
| Skill 校验 | ✅ 完成 | validate_skill() 已实现，preload_all() 启动时校验（含系统配置预加载）|
| 记忆系统 | ⚠️ 初级 | memory.get/save_action + user_profiles 表，仅单店、无跨店、无分层 |
| 边界控制 | ✅ 完成 | dispatcher 已有 out_of_scope 分支 + 24 条人设化拒绝文案，待验证 router prompt |
| 蒸馏管线 | ❌ 未开始 | 本地 Ollama 裸跑 qwen2.5:7b，无微调、无数据采集 |

### Skill 已完成清单（三次验证确认）

| 项目 | 状态 | 验证结果 |
|------|------|----------|
| base.py 业务硬编码清理 | ✅ 已完成 | 无 FAST_PATH_RULES、FAQ_INSTANT、FAQ_FUZZY、GAME_INSTANT、MAX_ITERATIONS_MAP 硬编码 |
| 旧 agent 文件清理 | ✅ 已完成 | agents/ 下仅剩 __init__.py（导出 skill_loader）和 base.py（通用执行引擎）|
| skill_loader 加载函数 | ✅ 已完成 | load_skill / load_skill_tools / load_skill_config / load_fast_paths / load_instant_answers / load_system_responses 全部实现，带 mtime 热更新 |
| validate_skill | ✅ 已完成 | 校验 skill.md / tools.json / fast_paths.json / instant_answers.json 格式 + tool 注册检查 |
| config.json | ✅ 全部 5 个 skill | 每个 skill 有 max_iterations 和 fallback_message |
| fast_paths.json | ✅ billing/fault/food | 含 keywords / required_context / tool / args 模板（$变量替换）|
| instant_answers.json | ✅ faq/game | faq: 13 条 exact + 10 条 fuzzy；game: 5 条 fuzzy |
| tools.json required_context | ✅ 全部 5 个 skill | 每个 tool 定义已包含 required_context 字段 |
| dispatcher 文案外部化 | ✅ 已完成 | skills/_system/responses.json 包含 greeting/complaint/security_denial/negative_feedback/clarify 全部文案，dispatcher 通过 load_system_responses() 读取 |
| preload 系统配置 | ✅ 已完成 | preload_all() 启动时预加载 _system/responses.json |

---

## 阶段一：Skill 体系 ✅ 已完成

### 已完成项

- [x] base.py 无任何业务硬编码，变为纯执行引擎
- [x] 5 个 skill 目录结构完整：skill.md / tools.json / config.json + 按需 fast_paths.json / instant_answers.json
- [x] skill_loader 支持所有配置文件的加载、热更新和校验
- [x] 旧 agent 文件清理完毕（agents/ 仅剩 __init__.py + base.py）
- [x] dispatcher 特殊意图文案迁至 skills/_system/responses.json（greeting / complaint / security_denial / negative_feedback / clarify / billing_auth / fault_machine）
- [x] skill_loader 新增 load_system_responses() 函数，带 mtime 热更新缓存
- [x] preload_all() 启动时预加载系统配置 + 所有 skill

### 待做（可选优化，不阻塞后续阶段）

1. **tools.json 可选字段扩展**：当前已有 name / params / required_context / description，可按需补充 `idempotent`（与 registry 缓存策略对齐）和 `result_template`（fast path 模板化回复）。不加也不影响现有功能。

2. **端到端新 skill 验证**：新增一个测试用 skill（如 "peripheral"，外设租借），只添加 skills/peripheral/ 目录，不改 Python 代码，验证全流程跑通。

3. ~~**router 合法意图列表动态化**~~ ✅ 已完成：dispatcher._build_decompose_system() 通过 list_skills() 动态生成可用意图列表。

4. ~~**fast path 结果处理策略配置化**~~ ✅ 已完成：base.py _try_fast_path 从 fast_paths.json 读取 result_type 字段（rag / ticket / summary），fault 的 fast_paths.json 已加 `"result_type": "ticket"`。

---

## 阶段二：记忆系统（预估 2-2.5 周）

**目标：** 三层记忆架构（事实→偏好→画像），本地完整可用，数据模型为未来云端同步预留接口

### 部署前提

每家网吧独立部署一套 langgraph-server + PostgreSQL + Ollama。用户入口为 site_id + machine_id。各店数据物理隔离，本地 DB 里只有本店数据。云端平台尚未搭建，但数据模型需为未来同步预留字段。

### 待确认决策（2026-04-03 提出，实施前必须对齐）

| # | 问题 | 状态 |
|---|------|------|
| 1 | **DB 连接方式**：memory_writer.py 需要直查 PG，现有系统用什么？asyncpg / SQLAlchemy async / 其他？ | 待确认 |
| 2 | **memory.get 迁移影响范围**：当前 schema 有 `site_id` 参数，单店部署后是否去掉？还是保持兼容、内部忽略？ | 待确认 |
| 3 | **intake 读取时机**：每轮对话都读画像，还是只在 session start 时读一次？ | 待确认 |
| 4 | **画像定时任务调度**：APScheduler 进程内、crontab、还是 Docker Compose 单独 scheduler 容器？ | 待确认 |
| 5 | **session flush 触发方**：前端主动调、后端空闲超时自动触发、还是两者都支持？ | 待确认 |

### 2.1 数据模型设计

在本地 PostgreSQL 中新建以下表（不动现有的 conversation_messages 和 user_profiles）：

**事实表 memory_facts（核心表）：**

```sql
CREATE TABLE memory_facts (
    id             BIGSERIAL PRIMARY KEY,
    user_id        VARCHAR(64)  NOT NULL,       -- paper_id（全局唯一用户标识）
    category       VARCHAR(32)  NOT NULL,       -- food / game / seat / social / spending / style
    key            VARCHAR(128) NOT NULL,       -- "favorite_drink", "main_game", "preferred_seat"
    value          TEXT         NOT NULL,       -- "可乐", "CS2", "A12"
    confidence     REAL         NOT NULL DEFAULT 0.5,
    source         VARCHAR(16)  NOT NULL DEFAULT 'inferred',  -- explicit（用户亲口说）/ inferred（行为推断）
    source_count   INT          NOT NULL DEFAULT 1,           -- 归纳自几次行为
    scope          VARCHAR(16)  NOT NULL DEFAULT 'local',     -- local / syncable / global
    sync_status    VARCHAR(16)  NOT NULL DEFAULT 'pending',   -- pending / synced / conflict（云端同步用）
    sync_version   BIGINT       NOT NULL DEFAULT 0,           -- 乐观锁版本号（云端同步用）
    origin_site_id VARCHAR(64),                -- 产生这条记录的网吧 ID（本店写自己的 site_id）
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    expired_at     TIMESTAMPTZ,                -- 过期时间，用于时间衰减
    UNIQUE(user_id, category, key)             -- 本地 DB 同一用户同一 key 只保留一条
);

CREATE INDEX idx_facts_user ON memory_facts(user_id);
CREATE INDEX idx_facts_sync ON memory_facts(sync_status) WHERE sync_status = 'pending';
```

**scope 字段说明（独立部署模型）：**

| scope | 含义 | 示例 | 未来云端行为 |
|-------|------|------|-------------|
| local | 只存本地，不上传 | 座位偏好、本店社交关系 | 不同步 |
| syncable | 本地产生，标记为待同步 | 游戏偏好、饮食口味、消费习惯 | session 结束后标记 pending，未来上传云端 |
| global | 从云端拉下来的全局画像数据 | 跨店汇总的偏好 | 现在为空，未来由云端下发填充 |

**画像表 memory_profiles：**

```sql
CREATE TABLE memory_profiles (
    user_id        VARCHAR(64) PRIMARY KEY,
    local_profile  TEXT,                        -- 本地画像（基于本店 facts 生成）
    global_profile TEXT,                        -- 全局画像（未来从云端拉取，现在为空）
    generated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    fact_count     INT         NOT NULL DEFAULT 0,
    sync_version   BIGINT      NOT NULL DEFAULT 0
);
```

**事实变更日志 memory_fact_log（审计 + 未来同步冲突排查）：**

```sql
CREATE TABLE memory_fact_log (
    id          BIGSERIAL PRIMARY KEY,
    user_id     VARCHAR(64) NOT NULL,
    action      VARCHAR(16) NOT NULL,           -- create / update / expire
    category    VARCHAR(32),
    key         VARCHAR(128),
    old_value   TEXT,
    new_value   TEXT,
    trigger     VARCHAR(32),                    -- session_end / explicit_update / decay_job
    session_id  VARCHAR(64),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 2.2 记忆写入（事实采集）

**写入时机：** Session 结束时批量处理，不在每轮对话后触发。

**采集流程：**

```
Session 结束
  → 收集本次所有 tool_calls 结果
  → 结构化提取（规则驱动，复用 conversation_store.py 的正则模式）：
      billing.balance 调用 → {category: "spending", key: "last_balance", value: "50.00", scope: "syncable"}
      food.order 调用    → {category: "food", key: "last_order", value: "可乐+炸鸡", scope: "syncable"}
      fault.report 调用  → {category: "device", key: "last_fault", value: "蓝屏", scope: "local"}
      游戏正则匹配       → {category: "game", key: "played_CS2", value: "CS2", scope: "syncable"}
  → 对话内容提取（LLM 辅助，仅对有显式偏好表达的对话）：
      用户说"我不喝可乐了" → {category: "food", key: "dislike_drink", value: "可乐", source: "explicit", scope: "syncable"}
  → 写入 memory_facts（UPSERT 逻辑：同 key 覆盖，confidence 递增）
  → origin_site_id 写入本店的 site_id
```

**scope 自动判断规则：**

| category | 默认 scope | 原因 |
|----------|-----------|------|
| seat / social | local | 座位布局和社交关系跟店绑定 |
| food / game / spending / style | syncable | 口味和偏好跨店有效 |

**key 命名规范：**

统一用 `{动词/形容词}_{对象}` 的小写蛇形格式，保证可枚举、不冲突：

| category | key 示例 | 说明 |
|----------|----------|------|
| food | `favorite_drink`, `favorite_snack`, `dislike_drink`, `last_order` | 偏好用 favorite_/dislike_ 前缀，最近一次用 last_ 前缀 |
| game | `main_game`, `played_{game_name}`, `preferred_genre` | 主力游戏用 main_，玩过的用 played_ 前缀 |
| seat | `preferred_seat`, `preferred_zone` | 座位/区域偏好 |
| spending | `last_balance`, `avg_session_cost`, `membership_tier` | 消费相关 |
| social | `group_with_{user_id}`, `avg_group_size` | 社交关系 |
| style | `preferred_time`, `session_frequency` | 行为风格 |

新增 key 时必须遵循此规范，memory_writer.py 中用常量定义所有合法 key。

**expired_at 赋值规则：**

| category | expired_at | 原因 |
|----------|-----------|------|
| food (last_order) | NOW() + 30天 | 上次点餐只在近期有参考价值 |
| spending (last_balance) | NOW() + 7天 | 余额变动频繁，短期过期 |
| game (main_game, played_*) | NULL（不过期） | 游戏偏好相对稳定 |
| food (favorite_*, dislike_*) | NULL（不过期） | 口味偏好长期有效 |
| seat / social | NULL（不过期） | 习惯性行为，长期有效 |
| style | NULL（不过期） | 行为风格长期有效 |

规则：事实性数据（last_ 前缀）设短过期，偏好性数据（favorite_/main_/preferred_）不设过期。memory_writer.py 中按 key 前缀自动赋值。

**实现位置：** 新增 `memory_writer.py`，在 `/v1/session/{session_id}/learn` 端点触发（替代现有 `learn_from_session()`）。

### 2.3 记忆读取（agent 上下文注入）

**读取时机：** intake 节点，用户上机时。

**读取逻辑：**

```sql
-- 1. 先查画像缓存
SELECT local_profile, global_profile FROM memory_profiles WHERE user_id = ?;

-- 2. 如果画像不存在或过期（>7天），从 facts 现场拼装
SELECT category, key, value, confidence, source
FROM memory_facts
WHERE user_id = ? AND (expired_at IS NULL OR expired_at > NOW())
ORDER BY confidence DESC, updated_at DESC
LIMIT 20;
```

**拼入 state.user_memory 的格式：**

```
【本店记忆】常坐 A12，上次点了炸鸡+雪碧，喜欢玩 CS2，3天前来过
【全局画像】（云端同步后填充，当前为空）
```

现在 global_profile 永远为空，agent 只看到本店记忆。未来云端上线后通过同步填充 global_profile，intake 的读取逻辑不需要改。

### 2.4 记忆冲突仲裁

本地独立部署时冲突场景简单（同一个 DB 不存在跨店并发写），只需两条规则：

1. **explicit 覆盖 inferred：** 用户亲口说的（source=explicit）直接覆盖旧值，confidence 设为 1.0
2. **inferred 累加：** 同一 key 多次推断，source_count + 1，confidence += 0.1（上限 0.9）

```python
async def upsert_fact(user_id, category, key, value, source, scope="syncable"):
    if source == "explicit":
        # 用户显式表达，直接覆盖
        await db.execute("""
            INSERT INTO memory_facts (user_id, category, key, value, confidence, source, scope, origin_site_id, sync_status)
            VALUES ($1, $2, $3, $4, 1.0, 'explicit', $5, $6, 'pending')
            ON CONFLICT (user_id, category, key) DO UPDATE SET
                value = $4, confidence = 1.0, source = 'explicit',
                scope = $5,  -- 显式更新 scope，防止旧值残留
                sync_status = 'pending', sync_version = memory_facts.sync_version + 1,
                updated_at = NOW()
        """, user_id, category, key, value, scope, SITE_ID)
    else:
        # 行为推断，累加 confidence
        await db.execute("""
            INSERT INTO memory_facts (user_id, category, key, value, confidence, source, scope, origin_site_id, sync_status)
            VALUES ($1, $2, $3, $4, 0.5, 'inferred', $5, $6, 'pending')
            ON CONFLICT (user_id, category, key) DO UPDATE SET
                value = $4,
                confidence = LEAST(memory_facts.confidence + 0.1, 0.9),
                source_count = memory_facts.source_count + 1,
                scope = $5,  -- 显式更新 scope，防止旧值残留
                sync_status = 'pending', sync_version = memory_facts.sync_version + 1,
                updated_at = NOW()
        """, user_id, category, key, value, scope, SITE_ID)
```

**未来云端冲突仲裁（现在不实现，记在这里）：** 当云端收到多个 site 上传的同一 user_id + category + key 时，按 `source=explicit 优先 > updated_at 更新 > confidence 更高` 排序取胜者。

### 2.5 画像生成（定时任务）

不在请求链路里做，用本地定时任务异步生成：

- **触发条件：** 用户的 fact 累计变更超过 5 条，或距上次生成超过 7 天
- **生成方式：** 用 LLM 对该用户的所有 local + syncable facts 做一次压缩总结，输出 ≤150 字的自然语言画像
- **LLM prompt 模板：**

```
你是网吧用户画像生成器。根据以下用户行为事实，生成一段简洁的用户画像描述（≤150字）。

要求：
- 用第三人称（"该用户"或"TA"）
- 按重要性排序：消费习惯 > 游戏偏好 > 饮食口味 > 社交特征 > 时间习惯
- 只写有数据支撑的内容，不要推测
- confidence < 0.5 的事实用"可能"修饰
- 输出纯文本，不要 markdown

用户事实：
{facts_formatted}
```

其中 `{facts_formatted}` 格式为每行一条：`[{category}] {key}: {value} (confidence: {confidence}, source: {source})`

- **存入：** memory_profiles.local_profile
- **模型选择：** 优先用云端大模型（DeepSeek），画像生成是异步任务不在请求链路，可容忍延迟；DeepSeek 不可用时用本地 Ollama 兜底

### 2.6 记忆 API 接口

| 端点 | 方法 | 说明 |
|------|------|------|
| `/v1/memory/{user_id}` | GET | 读取用户画像（local_profile + global_profile）|
| `/v1/memory/{user_id}/facts` | GET | 读取原始 facts（管理后台用）|
| `/v1/memory/{user_id}/facts` | POST | 手动写入/修正 fact |
| `/v1/session/{session_id}/flush` | POST | Session 结束时触发记忆提炼（替代现有 learn 端点）|
| `/v1/memory/sync/pending` | GET | 查询待同步记录（未来云端拉取用，现在预留）|
| `/v1/memory/sync/ack` | POST | 标记记录为已同步（未来云端回调用，现在预留）|

### 2.7 与现有系统的关系

| 现有模块 | 处理方式 |
|----------|----------|
| conversation_store.learn_from_session() | 提取逻辑（正则模式）迁移到 memory_writer.py，输出改为写 memory_facts 表 |
| user_profiles 表 | 保留不动，现有功能继续用；新功能读写 memory_facts + memory_profiles |
| tools/memory.py (memory.get) | **迁移方案：保持 memory.get 接口签名不变**，将内部实现从 `requests.get(MEMORY_API_URL)` 改为直接查本地 DB（`SELECT local_profile, global_profile FROM memory_profiles WHERE user_id = ?`）。调用方（intake 节点、skill prompt）无需任何修改。同时删除 MEMORY_API_URL 环境变量依赖。 |
| tools/memory.py (memory.save_action) | 保留，用于记录行为事件日志（与 fact 提取是两件事）|
| profile_learn_log 表 | 被 memory_fact_log 替代，保留做历史参考 |

### 2.8 为云端同步预留的设计

以下功能**现在不实现**，但数据模型已支持：

```
未来同步流程：
  定时任务（每 N 分钟）
    → SELECT * FROM memory_facts WHERE sync_status = 'pending' AND scope = 'syncable'
    → POST 到云端 /api/sync/upload
    → 云端合并多店数据，生成 global_profile
    → 本地 GET 云端 /api/sync/profile/{user_id}
    → 写入 memory_profiles.global_profile
    → UPDATE memory_facts SET sync_status = 'synced' WHERE ...
```

关键预留字段：sync_status、sync_version、origin_site_id、scope、global_profile。这些字段现阶段有默认值不影响本地使用，云端上线后直接启用。

### 阶段二交付物

- [ ] 三张新表建好（memory_facts / memory_profiles / memory_fact_log），migration 脚本就绪
- [ ] memory_writer.py 实现事实采集（复用现有正则模式 + UPSERT 写入）
  - [ ] 定义所有合法 key 的常量（遵循命名规范）
  - [ ] expired_at 按 key 前缀自动赋值（last_ 短过期，favorite_/main_ 不过期）
  - [ ] UPSERT 语句中 scope 显式出现在 UPDATE SET 中
- [ ] intake 节点改造：从 memory_profiles 读取画像注入 state.user_memory
- [ ] memory.get 迁移：内部实现改为直查本地 DB，接口签名不变，删除 MEMORY_API_URL 依赖
- [ ] 画像生成定时任务跑通（含 LLM prompt 模板）
- [ ] `/v1/session/{session_id}/flush` 端点替代现有 learn 逻辑
- [ ] 管理后台 API（facts 查询 / 手动修正）
- [ ] 验证：用户多次 session 后 facts 正确累积，画像自动生成且内容准确

---

## 阶段三：Out-of-Scope + 边界控制 ✅ 已完成

### 已完成项

- [x] dispatcher.py 第 121-126 行已有 out_of_scope 处理分支，通过 load_system_responses() 读取文案，随机抽取，零 LLM 成本
- [x] _system/responses.json 中已有 24 条人设化拒绝文案
- [x] _build_decompose_system() 通过 list_skills() 动态生成合法意图列表

### 待做（待验证 / 可选）

1. **router LLM prompt 确认**：需确认 router.py 的 LLM 分类 prompt 中已将 out_of_scope 列为合法输出意图，否则 LLM 不会输出这个分类
2. **faq skill.md 空结果兜底约束**：补充"知识库搜索为空时直接回复不确定，不要凭自己知识回答场景外问题"
3. **验证**：问"今天天气怎么样"、"帮我写代码"、"你觉得人生的意义是什么"，确认全部命中 out_of_scope

---

## 阶段四：蒸馏管线（预估 3-4 周）

**目标：** 本地 qwen2.5:7b 能稳定处理 80% 的高频请求，云端只处理长尾复杂问题

### 4.1 数据采集基础设施

**第一步：在生产环境记录所有请求-响应对。**

在 aggregator 节点后增加异步日志，结构化记录：

```json
{
  "timestamp": "2026-04-10T14:30:00+08:00",
  "user_message": "查一下余额",
  "intent": "billing",
  "intent_confidence": 0.95,
  "execution_path": "fast_path",
  "tools_called": ["billing.balance"],
  "final_response": "您的余额为 50.00 元",
  "response_quality": null,
  "llm_used": "deepseek-chat",
  "latency_ms": 320
}
```

存入 `distill_training_log` 表或直接写 JSONL 文件。

**第二步：累积 2-4 周的真实数据后开始蒸馏。**

### 4.2 蒸馏优先级（按请求频率排序）

根据网咖场景的业务特点，预估频率排序：

| 优先级 | 意图 | 预估占比 | 蒸馏难度 | 说明 |
|--------|------|----------|----------|------|
| P0 | billing（查余额） | ~25% | 低 | 关键词 + 调工具 + 模板回复，几乎不需要推理 |
| P0 | food（点餐） | ~20% | 低 | 菜单查询 + 下单确认，流程固定 |
| P1 | fault（报修） | ~15% | 中 | 需要一定的问题诊断能力 |
| P1 | faq（常见问题） | ~15% | 中 | 需要 RAG 检索 + 回答格式化 |
| P2 | game（游戏推荐） | ~10% | 高 | 需要理解用户模糊描述，推理能力要求最高 |
| P2 | greeting/complaint/other | ~15% | 低 | 模板回复，不需要蒸馏 |

**策略：** P0 先蒸馏，这两个意图覆盖 45% 的流量，且几乎不需要推理能力，7B 模型完全能胜任。

### 4.3 蒸馏方案

**Router 蒸馏（意图分类）：**

- 数据：从采集日志中提取 (user_message, intent) 对
- 格式：标准 SFT 数据集
- 目标：本地模型意图分类准确率 > 95%
- 方法：用云端大模型标注的结果作为 ground truth，微调 qwen2.5:7b
- 预计数据量：3000-5000 条覆盖所有意图 + 边界 case

**回复生成蒸馏（分意图进行）：**

- 数据：从采集日志中提取 (user_message + context + tool_result, final_response) 对
- 只蒸馏 P0/P1 意图的回复，P2 意图保持回云端
- 重点蒸馏的是"语气和格式"，不是推理能力
- 预计每个意图 500-1000 条高质量样本

### 4.4 本地-云端协作架构

```
用户请求 → 本地 Router（蒸馏后的 qwen2.5:7b）
  │
  ├── confidence ≥ 0.85 且 intent ∈ P0/P1
  │     → 本地执行（fast path / single shot）
  │     → 本地模型生成回复
  │
  ├── confidence ≥ 0.85 且 intent ∈ P2
  │     → 本地 router 分类结果可信
  │     → 但回复生成回云端（需要推理能力）
  │
  └── confidence < 0.85
        → 整个请求回云端处理
        → 结果记录到蒸馏日志（作为未来的训练数据）
```

### 4.5 模型下发机制

```
云端平台
  ├── 训练环境：收集各场所上报的数据 → 定期微调 → 生成新模型
  ├── 模型仓库：版本化管理蒸馏后的 gguf/qlora 文件
  └── 下发接口：场所拉取最新模型

场所端
  ├── 模型更新 Agent：定期检查云端是否有新版本
  ├── Ollama：加载新模型，平滑切换（先加载新模型 → 测试通过 → 切流量 → 卸载旧模型）
  └── 回退机制：新模型表现异常 → 自动回退到上一版本
```

**下发频率：** 建议每 2-4 周一个版本，不宜太频繁。每次下发附带 changelog 和基准测试分数。

### 4.6 质量监控

蒸馏后的本地模型需要持续监控：

- **意图分类准确率：** 与云端模型的分类结果对比，偏差 > 5% 触发告警
- **用户满意度代理指标：** 负面反馈率（"别推了"、"没用"、"不对"的出现频率）
- **Fallback 率：** 回云端的请求占比，应该逐步下降

### 阶段四交付物

- [ ] 数据采集管线上线，开始记录生产请求
- [ ] 累积足够数据后，完成 Router 蒸馏，本地意图分类准确率 > 95%
- [ ] P0 意图（billing + food）本地端到端跑通，不依赖云端
- [ ] 本地-云端 confidence 分流逻辑实现
- [ ] 模型下发 + 版本管理 + 回退机制
- [ ] 质量监控仪表盘

---

## 总体时间线

```
✅ 已完成      阶段一：Skill 体系
✅ 已完成      阶段三：Out-of-Scope（dispatcher 分支 + 24 条文案，待验证 router prompt）
第 1-3 周      阶段二：记忆系统（核心工作量，2-2.5 周）
第 1 周起      阶段四数据采集先行上线（不影响主流程，异步记录）
第 3-6 周      阶段四：蒸馏管线（基于已积累的真实数据）
```

**并行策略（2-3 人分工）：**

- 人员 A（后端）：直接开始阶段二（memory_facts 建表 + memory_writer.py + intake 改造）
- 人员 B（后端/全栈）：第 1 周搭阶段四数据采集管线 → 第 2 周起做阶段二管理后台 API
- 人员 C（如有）：第 1 周做画像生成定时任务 + 阶段三剩余验证项

---

## 阶段五：语音交互 — STT / TTS（规划中）

> **目标：** 支持语音输入输出，提升网吧场景交互体验（用户打游戏时不方便打字）
> **原则：** langgraph-server 只处理文本，语音处理在端侧或独立服务完成

### 架构决策：前端 STT + 前端 TTS

```
用户语音 → [端侧 STT] → 文本 → /v1/chat-messages → Agent 编排 → 文本 → [端侧 TTS] → 语音播报
```

**不在 langgraph-server 内集成语音模块**，理由：
1. 职责单一 — langgraph-server 专注意图编排，不碰音频流
2. 各端灵活 — QT 桌宠、网页、机器人各端可选最适合自己的方案
3. 延迟可控 — 端侧 STT 可流式（边说边转），不等音频上传
4. 成本低 — 浏览器 Web Speech API 免费，端侧 Whisper 无云端开销

### STT 方案（语音转文字）

| 端 | 推荐方案 | 备选 | 说明 |
|----|---------|------|------|
| QT 桌宠 | 系统语音识别 / Sherpa-ONNX | 讯飞 SDK | 本地离线，无网络延迟 |
| 网页前端 | Web Speech API | 阿里云/讯飞 WebSocket | 浏览器原生，零成本 |
| QQ 机器人 | 腾讯云 ASR / 讯飞 | — | QQ 语音消息需服务端转码 |
| 硬件终端（迎宾屏/音箱） | 独立 STT 微服务 | — | 无端侧算力时走服务端 Whisper |

### TTS 方案（文字转语音）

| 端 | 推荐方案 | 备选 | 说明 |
|----|---------|------|------|
| QT 桌宠 | Edge-TTS / pyttsx3 | 讯飞离线 TTS | Edge-TTS 免费、音质好、支持多角色 |
| 网页前端 | Web Speech Synthesis API | 阿里云 TTS | 浏览器原生 |
| QQ 机器人 | 语音消息发送（silk 格式） | — | 需 TTS 生成后转格式 |

### 服务端兜底：独立 STT/TTS 代理（按需部署）

仅当端侧无法处理时（如硬件终端），部署独立微服务：

```
POST /v1/audio/transcribe  — 音频 → 文本（Whisper / 讯飞）
POST /v1/audio/synthesize  — 文本 → 音频（Edge-TTS / VITS）
```

与 langgraph-server 完全解耦，可选部署。

### 语音角色设定

小八的语音人设：
- 音色：年轻活泼，偏中性
- 语速：偏快（网吧场景节奏快）
- Edge-TTS 推荐 voice：`zh-CN-XiaoyiNeural`（女声活泼）或 `zh-CN-YunxiNeural`（男声年轻）
- 可按商家偏好配置，存 care_rules 或 site 配置

### 实施依赖

1. QT 桌宠集成 STT/TTS（何建峰）
2. 网页前端集成 Web Speech API（前端开发）
3. [可选] 独立 STT/TTS 微服务（当有硬件终端需求时）

---

## 风险和注意事项

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| Skill 热加载导致线上配置错误 | 服务回复质量下降 | 阶段一的 validate_skill 校验机制 |
| 记忆系统增加 intake 延迟 | 首次响应变慢 | 画像缓存在 Redis，intake 读缓存而不是直查 DB |
| 蒸馏后模型在边界 case 表现差 | 用户体验不一致 | confidence 分流 + 自动回退机制 |
| 跨店记忆同步在弱网环境丢数据 | 用户画像不完整 | Session 结束时本地先存，网络恢复后异步上传 |
| out_of_scope 误杀正常问题 | 用户被拒绝回答 | 白名单优先：先匹配合法意图，匹配不上才归 out_of_scope |
