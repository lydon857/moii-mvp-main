# Issue #50 Agent 集成方案 — 超范围问题自动落库 + 平台同步预留

> **分支**：`feature/issue-50-unresolved`（base: `feature/ai-enhance-v2`）
> **版本**：v1（2026-04-15）
> **Owner**：邓晖（全栈：场所侧 + 管理端 + 平台同步预留）
> **范围**：W3 本周 PR 只做**场所侧闭环 + 平台同步预留壳**；平台侧真实开发延后。
> **关联 Issue**：#50 — 超出 Agent 能力范围的问题自动落库，管理端可见并可反哺知识库。

---

## 一、目标

1. Agent 遇到"答不上来 / 超范围 / 工具全失败"的问题时，**自动落 `unresolved_questions` 表**（不依赖用户点反馈按钮）
2. 管理端可查看 / 标记已处理 / 导出到 FAQ 知识库
3. 数据预留**平台同步通道**：字段 + 模块壳 + 配置开关齐全，连 URL 填进去就能跑

**非目标**（挪 W4+）：
- 平台侧接收端点真实实现
- 用户画像（`memory_user_profile`）的平台同步逻辑
- 管理端复杂分析（分类统计、热词云）

---

## 二、表结构

### 2.1 `unresolved_questions` 新建

```sql
CREATE TABLE IF NOT EXISTS unresolved_questions (
    id               BIGSERIAL PRIMARY KEY,
    paper_id         VARCHAR(64),                    -- 可空（匿名会话）
    site_id          VARCHAR(64)  NOT NULL,          -- 多店隔离必填
    conversation_id  VARCHAR(64),                    -- 追溯上下文
    question         TEXT         NOT NULL,          -- 用户原始消息
    intent           VARCHAR(32),                    -- router 判断的意图（可能是 out_of_scope）
    agent_name       VARCHAR(32),                    -- 执行的 agent（faq/billing/food/...）
    trigger_reason   VARCHAR(32)  NOT NULL,          -- empty_answer | dont_know_phrase | tools_all_failed | out_of_scope
    agent_response   TEXT,                           -- agent 实际回复（诊断用）
    tool_calls       JSONB,                          -- 调用的 tool 列表及结果（诊断用）
    status           VARCHAR(16)  NOT NULL DEFAULT 'pending',
                                                     -- pending | resolved | ignored | duplicate
    resolved_by      VARCHAR(64),
    resolved_answer  TEXT,                           -- 运营补的答案，可回灌 FAQ
    resolved_at      TIMESTAMPTZ,
    -- ── 平台同步预留（W3 只留字段，W4+ 真实开发） ──
    synced_to_platform BOOL        NOT NULL DEFAULT false,
    synced_at          TIMESTAMPTZ,
    sync_error         TEXT,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_unresolved_site_status
    ON unresolved_questions(site_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_unresolved_sync
    ON unresolved_questions(synced_to_platform, created_at)
    WHERE synced_to_platform = false;
```

### 2.2 `memory_profiles` / `memory_facts` 加平台同步列（复用记忆系统基建）

```sql
ALTER TABLE memory_profiles
    ADD COLUMN IF NOT EXISTS synced_to_platform BOOL        NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS synced_at          TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS sync_error         TEXT;

-- memory_facts 已有 sync_status / sync_version 字段，不重复加，
-- W4 同步模块使用已有列即可。
```

### 2.3 迁移策略

跟语音/记忆一样走 `db_pool._ensure_*` 冷启动自动建表/改列，无需独立 migration 工具。

- 新增 `_ensure_unresolved_table(conn)`
- 在 `_ensure_memory_tables` 末尾追加 `ALTER TABLE memory_profiles ADD COLUMN IF NOT EXISTS ...`（幂等）

---

## 三、Dispatcher 后置钩子

### 3.1 触发点

在 `dispatcher_node` **返回之前**，检查 `agent_results`，命中任一条就触发 `save_unresolved_question`：

| 触发名 | 判定条件 | 典型来源 |
|---|---|---|
| `out_of_scope` | `intent == "out_of_scope"` | router 已判出 |
| `empty_answer` | `agent_results[0].result.answer` 为空 / 空白 | FAQ 检索 0 命中 |
| `dont_know_phrase` | answer 含"不知道 / 查不到 / 无法回答 / 帮不上忙"等关键词 | LLM 兜底话术 |
| `tools_all_failed` | `tool_calls` 非空，且全部 `success=false` | 上游 API 全挂 |

**多意图场景**：对每个 sub_task 独立判定；只要任一子任务命中，就单独落一条。

### 3.2 钩子实现骨架

```python
# nodes/dispatcher.py

_DONT_KNOW_KW = ("不知道", "查不到", "无法回答", "帮不上忙", "不太清楚", "没找到")

def _should_capture(intent: str, result: dict) -> str | None:
    """返回 trigger_reason 或 None；不写 DB、不抛异常。"""
    if intent == "out_of_scope":
        return "out_of_scope"
    answer = (result or {}).get("answer", "") or ""
    if not answer.strip():
        return "empty_answer"
    if any(kw in answer for kw in _DONT_KNOW_KW):
        return "dont_know_phrase"
    tool_calls = (result or {}).get("tool_calls") or []
    if tool_calls and all(not tc.get("success", True) for tc in tool_calls):
        return "tools_all_failed"
    return None

async def _capture_unresolved(state, agent_results):
    """末端兜底；失败不影响主流程"""
    try:
        from unresolved_store import save_unresolved_question
        last_msg = get_last_user_message(state)
        for r in agent_results:
            reason = _should_capture(r.get("intent", ""), r.get("result") or {})
            if not reason:
                continue
            await save_unresolved_question(
                paper_id=state.get("paper_id") or None,
                site_id=state.get("site_id") or "",
                conversation_id=state.get("conversation_id"),
                question=last_msg,
                intent=r.get("intent"),
                agent_name=r.get("intent"),
                trigger_reason=reason,
                agent_response=(r.get("result") or {}).get("answer", ""),
                tool_calls=(r.get("result") or {}).get("tool_calls"),
            )
    except Exception as e:
        logger.warning("capture_unresolved failed: %s", e)
```

在 `dispatcher_node` return 前：

```python
await _capture_unresolved(state, agent_results)
return {"agent_results": agent_results}
```

**设计要点**：
- 钩子**纯观察 + 兜底**，不修改 `agent_results`
- `try/except` 包裹，DB 挂掉也不影响用户看到回复
- `site_id` 必填是多店隔离硬约束（`memory_writer` 的经验教训）

### 3.3 去重策略（MVP 先不上）

相同 `(site_id, paper_id, question)` 24h 内重复出现不再落第二条 → 用 `LEFT JOIN` 查近期即可，若被证明真成问题再加。**MVP 不做**，避免过度设计。

---

## 四、Tool：`save_unresolved_question`

### 4.1 接口

```python
# langgraph-server/unresolved_store.py

async def save_unresolved_question(
    *,
    site_id: str,
    question: str,
    trigger_reason: str,
    paper_id: str | None = None,
    conversation_id: str | None = None,
    intent: str | None = None,
    agent_name: str | None = None,
    agent_response: str | None = None,
    tool_calls: list | None = None,
) -> int:
    """写 unresolved_questions 返回新 id；失败抛异常由上层 catch。"""
```

**不暴露给 LLM tool_use**（只由 dispatcher 钩子内部调用），因此也不放 `tools/` 目录（避免被 `tools/__init__.py` eager-import 卷入注册），直接作为顶层 `unresolved_store.py` 模块存在（和 `memory_writer.py` / `conversation_store.py` 同级）。

### 4.2 单元测试（`tests/test_unresolved.py`）

- `test_save_basic` — 正常写入，字段齐全
- `test_save_minimal` — 只传必填字段，可空字段正确为 NULL
- `test_site_id_required` — 空 `site_id` 抛 `ValueError`
- `test_tool_calls_jsonb_roundtrip` — list[dict] 能 JSONB 存取不丢类型

---

## 五、平台同步预留模块

### 5.1 目录

```
langgraph-server/
└── platform_sync/
    ├── __init__.py
    ├── client.py         # HTTP 客户端 + HMAC-SHA256 签名（占位可调用）
    ├── unresolved.py     # sync_unresolved_batch() - W3 只做 noop + log
    └── profile.py        # sync_profile_batch()   - W3 只做 noop + log（W4 实现）
```

### 5.2 `client.py` 签名约定（提前锁死协议）

即使本周不发请求，签名协议先定好，平台侧开发时不用回头改：

```
POST {PLATFORM_SYNC_URL}/v1/sync/{resource}
Headers:
    X-Site-Id: {site_id}
    X-Timestamp: {unix_ms}
    X-Signature: HMAC_SHA256(PLATFORM_SIGN_KEY, f"{site_id}\n{timestamp}\n{sha256(body)}")
    Content-Type: application/json
Body:
    {"items": [...], "batch_id": "uuid", "schema_version": 1}
```

W3 实现 `sign_request()` 纯函数 + `post_batch()` 方法；`post_batch()` 在 `PLATFORM_SYNC_ENABLED=false` 时**直接 return**，只打一行 debug log。

### 5.3 `unresolved.py` 骨架（W3 交付）

```python
from platform_sync.client import PlatformSyncClient
from config import PLATFORM_SYNC_ENABLED

async def sync_unresolved_batch(limit: int = 100) -> dict:
    """查 synced_to_platform=false 的记录，批量推平台。
    W3: 仅在 PLATFORM_SYNC_ENABLED=true 时真跑；默认 noop + log。
    """
    if not PLATFORM_SYNC_ENABLED:
        logger.debug("platform_sync disabled, skipping unresolved batch")
        return {"skipped": True, "reason": "disabled"}
    # TODO(W4+): 真正拉数据、调 client、回填 synced_to_platform/synced_at
    raise NotImplementedError("platform sync not implemented yet")
```

### 5.4 定时任务占位

`scheduler/platform_sync_job.py`：APScheduler 每 5 min 跑一次，默认**不注册到 main.py**，通过 `PLATFORM_SYNC_ENABLED` + `PLATFORM_SYNC_INTERVAL_SEC` 控制。

### 5.5 配置（`.env.example` 追加）

```env
# ── 平台同步（W3 预留，默认关闭） ──
PLATFORM_SYNC_ENABLED=false
PLATFORM_SYNC_URL=
PLATFORM_SIGN_KEY=
PLATFORM_SYNC_INTERVAL_SEC=300
PLATFORM_SYNC_BATCH_SIZE=100
```

---

## 六、管理端（MVP 最简）

### 6.1 优先 REST 端点（admin 前端由何建峰 W4 接）

```
GET  /admin/unresolved?site_id=&status=pending&limit=50
     → {items: [...], total}

POST /admin/unresolved/{id}/resolve
     body: {resolved_answer: "...", resolved_by: "..."}
     → {id, status: "resolved"}

POST /admin/unresolved/{id}/ignore
     → {id, status: "ignored"}
```

鉴权复用 `LANGGRAPH_API_TOKEN`。

### 6.2 不在本 PR 做

- 前端列表页（等何建峰 W4）
- 导出 CSV / 回灌 FAQ 一键按钮（W4+）
- 按关键词搜索 / 分类统计（按需）

---

## 七、验收（W3 周五）

| # | 场景 | 期望 |
|---|------|------|
| 1 | "今天天气怎么样" | router → out_of_scope；`unresolved_questions` 多一条 `trigger_reason=out_of_scope` |
| 2 | "你们家营业到几点？"（FAQ 无此条目） | agent answer 包含"不知道" → 落 `dont_know_phrase` |
| 3 | 菜单 API 故意 mock 500 → "有什么吃的" | food agent tool 全失败 → 落 `tools_all_failed` |
| 4 | 正常问答（"充100送多少"） | **不落库** |
| 5 | `GET /admin/unresolved?status=pending` | 能看到上述 3 条 |
| 6 | `POST /admin/unresolved/{id}/resolve` | status 变 resolved，resolved_answer 落库 |
| 7 | `PLATFORM_SYNC_ENABLED=false` → 定时任务触发 | 只有 debug log，不报错，不访问网络 |

---

## 八、工期

| # | 任务 | 预估 | 依赖 |
|---|------|------|------|
| 1 | 本方案文档 | 1h | ✅ 今天 |
| 2 | migration（表 + 列） + db_pool 钩子 | 1h | — |
| 3 | `tools/unresolved.py` + 4 单测 | 1.5h | #2 |
| 4 | dispatcher 钩子 + 集成测试 | 1.5h | #3 |
| 5 | `platform_sync/` 壳模块 + 配置 | 1h | — |
| 6 | `/admin/unresolved` REST 三端点 | 1.5h | #2 |
| 7 | E2E 手测 7 场景 + 发 PR | 1h | all |

**总计** ~8.5h（约 1.5 天）→ **今天下午 + 明天早上**收尾，不挤压周四 Prompt 调优。

---

## 九、风险与兜底

| 风险 | 兜底 |
|------|------|
| "不知道"关键词误杀正常对话（如 "我不知道要点啥，你推荐一下"） | 关键词匹配仅针对 **agent 回复**，不针对用户消息；用户消息里的"不知道"走正常 agent |
| dispatcher 钩子拖慢响应 | 改成 `asyncio.create_task(_capture_unresolved(...))` fire-and-forget |
| DB 挂钩子抛异常 | try/except 已包住；钩子失败只丢掉该条 unresolved，不影响用户体验 |
| `site_id` 为空漏写 | 写表前断言 + log.warning；多店场景下游查询自然过滤掉无 site_id 的脏数据 |
| 平台同步协议后期改签名 | v3.3 签名里带 `schema_version`，向后兼容时平台侧按版本分派 |

---

## 十、文档索引

| 类型 | 路径 |
|------|------|
| 本方案（v1） | `docs/project-management/issue_50_agent_integration.md` |
| W3 任务规划 | `docs/project-management/W3_邓晖任务规划_2026-04-14.md` |
| 记忆系统方案（同步字段参考） | `docs/architecture/phase2_memory_system_v2.md` |
| GitHub Issue | #50 |
