# 记忆系统 E2E 验收方案（P0-C）

> **场景**："老样子来份可乐？" — 新用户经过 3 次对话形成偏好，下次进店 Agent 主动引用
> **作者**：邓晖
> **日期**：2026-04-14
> **状态**：⏳ 待执行（依赖：Codex 命名规范重构完成 + langgraph-server 容器 rebuild）
>
> **前置条件**：
> - `feature/ai-enhance-v2` 分支已完成 `user_id → paper_id` / `store_id → site_id` 重命名
> - `memory_facts` / `memory_profiles` / `memory_fact_log` 三张表列名为 `paper_id`
> - `moii-langgraph-server` 容器 rebuild 加载新代码

---

## 一、环境参数

| 项 | 值 |
|---|---|
| langgraph-server | `http://localhost:8100` |
| Dify 入口（可选） | `http://localhost/v1` |
| PG | `postgresql://postgres:***@localhost:5433/moii`（DB_PASSWORD 从 `.env.production` 取） |
| 测试 paper_id | `e2e_memory_20260414` |
| 测试 site_id | `e2e_site` |

---

## 二、场景流程

### Session 1：偏好采集
三条消息循序透露"喜欢可乐"这一偏好：

| # | 用户消息 | 预期提取 |
|---|---------|---------|
| 1 | 老板来瓶可乐 | `food.favorite_drinks=["可乐"]` (source=explicit) |
| 2 | 再来一瓶可乐吧，我就爱喝这个 | 同 key 合并（仍 ["可乐"]）；confidence 保持 1.0 |
| 3 | 嗯老样子，可乐 | 同上 |

**会话结束 → 调用 `/v1/session/{conversation_id}/flush`** 触发 `extract_and_save_facts`。

### 画像生成
- 触发 `profile_generator` 或等定时任务
- `memory_profiles.local_profile` 应含"可乐"关键词

### Session 2：验证注入
新建 conversation，发送："老样子来一份" 或 "老规矩"
- intake 节点应从 `memory_profiles` 读 profile 注入 `state.user_memory`
- Agent 回复应引用"可乐"（例如"上次你点的可乐，还要吗？"）

---

## 三、API 调用清单

### 1. 清理（测试开始前）
```sql
DELETE FROM memory_facts WHERE paper_id = 'e2e_memory_20260414';
DELETE FROM memory_profiles WHERE paper_id = 'e2e_memory_20260414';
DELETE FROM memory_fact_log WHERE paper_id = 'e2e_memory_20260414';
DELETE FROM conversation_messages WHERE paper_id = 'e2e_memory_20260414';
DELETE FROM user_sessions WHERE paper_id = 'e2e_memory_20260414';
-- 保留 user_profiles 行，否则身份校验不通过
INSERT INTO user_profiles (paper_id) VALUES ('e2e_memory_20260414')
    ON CONFLICT DO NOTHING;
```

### 2. 发消息
通过 Dify 入口或直接打 langgraph（以 Codex 改完后的 main.py 暴露的端点为准）：

```bash
curl -X POST http://localhost:8100/v1/chat-messages \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" \
  -d '{
    "query": "老板来瓶可乐",
    "conversation_id": "e2e_conv_1",
    "inputs": {
      "paper_id": "e2e_memory_20260414",
      "site_id": "e2e_site"
    }
  }'
```

### 3. Flush
```bash
curl -X POST http://localhost:8100/v1/session/e2e_conv_1/flush \
  -H "Content-Type: application/json" \
  -d '{
    "paper_id": "e2e_memory_20260414",
    "site_id": "e2e_site"
  }'
```
**预期返回**：`{"facts_count": ≥1, "facts": [...], "site_id": "e2e_site"}`

### 4. 画像生成
```bash
# TODO(邓晖): Codex 完成后填入实际触发端点
# 可能是 POST /v1/memory/profile/generate 或等定时任务
```

---

## 四、验收断言（SQL）

### A. Facts 累积正确
```sql
SELECT category, key, value, source, confidence, source_count, origin_site_id
FROM memory_facts
WHERE paper_id = 'e2e_memory_20260414'
ORDER BY category, key;
```
**预期**：
- 至少 1 行 `category='food', key='favorite_drinks'`
- `value` 里 JSON 数组含 `"可乐"`
- `source='explicit'`，`confidence>=1.0`
- `source_count >= 3`（三次消息累加）
- `origin_site_id='e2e_site'`（**关键：验证 P0-B 修复 — 不再为空**）

### B. 日志留痕
```sql
SELECT action, category, key, old_value, new_value, trigger
FROM memory_fact_log
WHERE paper_id = 'e2e_memory_20260414'
ORDER BY created_at;
```
**预期**：第 1 条 `action='create'`，后续 `action='merge'` 或 `action='update'`

### C. 画像生成
```sql
SELECT local_profile, global_profile, fact_count, generated_at
FROM memory_profiles
WHERE paper_id = 'e2e_memory_20260414';
```
**预期**：`local_profile` ≤ 150 字，内容含"可乐"

### D. Session 2 注入验证（Agent 回复层）
检查 Session 2 回复文本：
- 包含关键词"可乐"（不区分大小写）
- 或包含上下文引用（"老规矩"、"老样子"、"你上次"、"还是"）

---

## 五、失败场景处理

| 症状 | 可能原因 | 排查 |
|------|---------|------|
| `facts_count=0, skipped="unverified_user"` | 未在 `user_profiles` 插入行 | 重跑步骤 1 清理 |
| `origin_site_id` 为 NULL | P0-B 修复未生效 / 容器未 rebuild | `docker logs moii-langgraph-server \| grep site_id` |
| Session 2 Agent 未引用可乐 | intake 未注入 / Agent prompt 没用到 `state.user_memory` | 看 Langfuse trace，检查 intake 的 state dump |
| facts 有但没触发画像生成 | 定时任务未跑 / 手动触发端点未调 | 查 profile_generator 触发条件（5+ facts 或 7 天） |

---

## 六、执行清单（勾选）

- [ ] 1. Codex 命名重构完成，4 单测 pass
- [ ] 2. `docker compose up -d --build langgraph-server` rebuild 容器
- [ ] 3. 容器启动后 `curl :8100/health` OK
- [ ] 4. 执行清理 SQL
- [ ] 5. Session 1 三条消息发完
- [ ] 6. Flush 接口返回 `facts_count >= 1`
- [ ] 7. 断言 A/B/C SQL 全部通过
- [ ] 8. 触发画像生成
- [ ] 9. Session 2 消息发送，Agent 回复包含"可乐"
- [ ] 10. 失败回归：清空 `memory_profiles` 后重发 Session 2，预期 Agent **不**引用可乐（证明注入生效）
- [ ] 11. 填写 `docs/testing/memory_e2e_report.md` 结果

---

## 七、产出

- `docs/testing/memory_e2e_report.md` — 实跑结果 + 截图 + Langfuse trace 链接
- `scripts/test_memory_e2e.py` — 可重跑的自动化脚本（Codex 完工后补）
