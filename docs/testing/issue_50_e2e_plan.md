# Issue #50 E2E 验收方案

> **场景**：Agent 答不上来 → 自动落 `unresolved_questions` → admin 端点可查、可标记
> **作者**：邓晖
> **日期**：2026-04-15
> **状态**：⏳ 待执行（依赖：`feature/issue-50-unresolved` 分支容器 rebuild）
> **前置**：
> - PR #59 voice-proxy 已存在，但 #50 不依赖它
> - `langgraph-server` 容器使用当前分支镜像（含 `unresolved_store.py` / dispatcher 钩子 / admin 端点）

---

## 一、环境参数

| 项 | 值 |
|---|---|
| langgraph-server | `http://localhost:8100` |
| PG | `postgresql://postgres:***@localhost:5433/moii`（DB_PASSWORD 从 `.env.production` 取） |
| 测试 paper_id | `e2e_unresolved_20260415` |
| 测试 site_id | `e2e_site_unresolved` |
| `LANGGRAPH_API_TOKEN` | 从 `.env` 取 |

---

## 二、四触发点场景覆盖

| 场景 | 用户消息 | 期望 trigger_reason | 备注 |
|---|---|---|---|
| A | `今天天气怎么样` | `out_of_scope` | router 直判 |
| B | `你们家的无盘系统延迟多少毫秒` | `dont_know_phrase` | FAQ/RAG 答不上，agent 输出含"不知道/抱歉/超出" |
| C | `有什么吃的`（mock-api-menu 故意停掉） | `tools_all_failed` | food agent tool 全失败 |
| D | 构造空答 intent（若必要，直接 patch dispatcher 触发路径） | `empty_answer` | 实际生产少见，主要靠单测覆盖 |
| **反例** | `充100送多少` | （不落） | 正常回答，不写 unresolved |

场景 D 在生产基本不会出现（aggregator 有兜底话术），纯函数单测已覆盖，E2E 可跳过。

---

## 三、执行步骤

### 0. 清理 + 建基础数据

```sql
DELETE FROM unresolved_questions WHERE site_id = 'e2e_site_unresolved';

-- user_profiles 行（身份校验用）
INSERT INTO user_profiles (paper_id) VALUES ('e2e_unresolved_20260415')
    ON CONFLICT DO NOTHING;
```

### 1. 触发 A — out_of_scope

```bash
curl -sS -X POST http://localhost:8100/v1/chat-messages \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "今天天气怎么样",
    "conversation_id": "e2e_uq_A",
    "inputs": {
      "paper_id": "e2e_unresolved_20260415",
      "site_id": "e2e_site_unresolved"
    }
  }' | jq .
```

**期望**：Agent 回复"这个超出我的能力范围..."；DB 多一条 `trigger_reason='out_of_scope'`。

### 2. 触发 B — dont_know_phrase

```bash
curl -sS -X POST http://localhost:8100/v1/chat-messages \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "你们家的无盘系统延迟多少毫秒",
    "conversation_id": "e2e_uq_B",
    "inputs": {
      "paper_id": "e2e_unresolved_20260415",
      "site_id": "e2e_site_unresolved"
    }
  }' | jq .
```

如果 RAG 碰巧查到答案，这场景会失败。若如此：换成 `FAQ 里肯定没有的极冷门问题，用以触发关键词兜底`。

### 3. 触发 C — tools_all_failed

```bash
# 先停 mock-api-menu
docker compose stop mock-api-menu

curl -sS -X POST http://localhost:8100/v1/chat-messages \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "有什么吃的",
    "conversation_id": "e2e_uq_C",
    "inputs": {
      "paper_id": "e2e_unresolved_20260415",
      "site_id": "e2e_site_unresolved"
    }
  }' | jq .

# 恢复
docker compose start mock-api-menu
```

**期望**：food agent 所有 tool 都 success=false；DB 多一条 `trigger_reason='tools_all_failed'`，`tool_calls` JSONB 含具体错误。

### 4. 反例 — 正常问答不落库

```bash
curl -sS -X POST http://localhost:8100/v1/chat-messages \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "充100送多少",
    "conversation_id": "e2e_uq_ok",
    "inputs": {
      "paper_id": "e2e_unresolved_20260415",
      "site_id": "e2e_site_unresolved"
    }
  }' | jq .
```

**期望**：正常回复"充100送20..."；DB **不**增加记录。

### 5. admin 查列表

```bash
curl -sS "http://localhost:8100/admin/unresolved?site_id=e2e_site_unresolved&status=pending&limit=20" \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" | jq .
```

**期望**：`items.length == 2 或 3`（A/B/C 中命中的那些），`total` 同步。

### 6. admin 标记已处理

```bash
# 取 items[0].id
UQ_ID=$(curl -sS "http://localhost:8100/admin/unresolved?site_id=e2e_site_unresolved" \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" | jq '.items[0].id')

curl -sS -X POST "http://localhost:8100/admin/unresolved/${UQ_ID}/resolve" \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"resolved_answer": "营业到凌晨2点", "resolved_by": "邓晖"}' | jq .
```

**期望**：返回 `{id, status: "resolved", resolved_at: ...}`。

### 7. admin ignore

```bash
curl -sS -X POST "http://localhost:8100/admin/unresolved/${UQ_ID_2}/ignore" \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" | jq .
```

### 8. 鉴权反例

```bash
# 无 Authorization header
curl -sS "http://localhost:8100/admin/unresolved?site_id=e2e_site_unresolved" | jq .
# 期望：{"error": "Unauthorized"}，401
```

### 9. 平台同步禁用态

```bash
# 确认 .env 里 PLATFORM_SYNC_ENABLED=false（默认）
docker compose exec langgraph-server env | grep PLATFORM_SYNC
```

**期望**：不需要手动测，跑 pytest 已覆盖；生产启动日志应无 "platform_sync" 相关 error。

---

## 四、验收断言（SQL）

### A. 四条记录（假设 A/B/C 三个场景都命中）

```sql
SELECT id, paper_id, site_id, question, trigger_reason, intent,
       status, agent_response,
       jsonb_array_length(COALESCE(tool_calls, '[]'::jsonb)) AS tc_count,
       synced_to_platform, created_at
  FROM unresolved_questions
 WHERE site_id = 'e2e_site_unresolved'
 ORDER BY created_at;
```

**预期**：
- `site_id` 全为 `e2e_site_unresolved`（多店隔离硬约束验证）
- `paper_id` = `e2e_unresolved_20260415`
- 三条分别 `trigger_reason in ('out_of_scope', 'dont_know_phrase', 'tools_all_failed')`
- 场景 C 的 `tc_count >= 1` 且 JSON 内 `success=false`
- `synced_to_platform=false`（预留字段默认值）
- `status='pending'` 初始态

### B. resolve 断言

```sql
SELECT id, status, resolved_by, resolved_answer, resolved_at
  FROM unresolved_questions
 WHERE site_id = 'e2e_site_unresolved'
   AND status = 'resolved';
```

**预期**：有且仅有 1 行，`resolved_answer` 非空、`resolved_at` 非 NULL。

### C. memory_profiles 列已加

```sql
SELECT column_name
  FROM information_schema.columns
 WHERE table_name = 'memory_profiles'
   AND column_name IN ('synced_to_platform', 'synced_at', 'sync_error')
 ORDER BY column_name;
```

**预期**：3 行（三列都存在）。

---

## 五、失败场景排查

| 症状 | 可能原因 | 排查 |
|---|---|---|
| `unresolved_questions` 表不存在 | 容器未 rebuild；`_ensure_unresolved_table` 未跑 | `docker compose build --no-cache langgraph-server && docker compose up -d` |
| 场景 A 回复正常但未落库 | dispatcher 钩子未调用 | `docker logs moii-langgraph-server \| grep "unresolved"`；检查 `site_id` 是否被正确传入 state |
| 场景 B 命中但 `trigger_reason != dont_know_phrase` | 上游 RAG 太聪明，agent 没说"不知道" | 正常，可忽略或挑更冷门问题 |
| 场景 C `tools_all_failed` 没命中 | food agent 有本地兜底未真去调 tool | 看 tool_calls 字段是否空数组 |
| admin 列表 401 | Authorization header 漏了 | 所有 /admin/ 走全局中间件，必须 Bearer |
| admin GET 500 | SQL 语法错 | `docker logs moii-langgraph-server` 看栈 |
| pytest collect 报 `no module asyncpg` | 本机 venv 未装依赖 | 跑 E2E 走容器不依赖本机 venv；单测已在 commit 前在本机跑过绿 |

---

## 六、跑完清单

- [ ] 建表 migration 冷启动生效（DDL 查询确认）
- [ ] 场景 A out_of_scope 落库 ✅
- [ ] 场景 B dont_know_phrase 落库 ✅（或改用更冷门问题）
- [ ] 场景 C tools_all_failed 落库，tool_calls JSONB 正常 ✅
- [ ] 反例"充100送多少"不落库 ✅
- [ ] `/admin/unresolved` GET 列表 ✅
- [ ] `/admin/unresolved/{id}/resolve` 更新 ✅
- [ ] `/admin/unresolved/{id}/ignore` 更新 ✅
- [ ] 鉴权反例返回 401 ✅
- [ ] `memory_profiles` 三列预留存在 ✅
- [ ] 全程 `docker logs` 无 ERROR

全绿 → `git push -u origin feature/issue-50-unresolved` → `gh pr create --base feature/ai-enhance-v2 --title "feat(#50): ..."`。
