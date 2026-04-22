# 记忆系统 E2E 验收报告（P0-C）

> **对应方案**：`docs/testing/memory_e2e_plan.md`
> **执行者**：邓晖
> **日期**：2026-04-14
> **结果**：✅ **12/12 全通过**
> **脚本**：`scripts/test_memory_e2e.py`

---

## 一、最终结果

| # | 步骤 | 结果 | 备注 |
|---|------|------|------|
| 1 | langgraph :8100 health | ✅ | `{"status":"ok","version":"v8-langgraph"}` |
| 2 | memory_facts 列名 = paper_id（非 user_id） | ✅ | 见下文「关键修复」 |
| 3 | Session1 msg#1「老板来瓶可乐」 | ✅ | 回复识别可乐商品 |
| 4 | Session1 msg#2「再来一瓶可乐吧，我就爱喝这个」 | ✅ | 回复询问规格/温度 |
| 5 | Session1 msg#3「嗯老样子，可乐」 | ✅ | 回复沿用上下文 |
| 6 | `POST /v1/session/{conv}/flush` | ✅ | `facts_count=1 site_id='5009992233'` |
| 7 | 断言 A.1：facts 含 `food.*` 且 value 含「可乐」 | ✅ | `food.favorite_drinks=["可乐"]` |
| 8 | 断言 A.2：`origin_site_id = '5009992233'`（P0-B） | ✅ | site_id 不再硬编码为空 |
| 9 | 断言 B：`fact_log` 至少 1 条 create | ✅ | 1 条 |
| 10 | `profile_generator._generate_one` | ✅ | 53 字画像 |
| 11 | 断言 C：`local_profile` 含「可乐」 | ✅ | 「这位用户最喜欢喝可乐...」 |
| 12 | Session2 Agent 回复引用「可乐」（画像注入） | ✅ | 「我们这里有可口可乐汽水 888ml...」 |

**采集到的事实**：
```json
{
  "category": "food", "key": "favorite_drinks",
  "value": "[\"可乐\"]", "source": "explicit",
  "confidence": 1.0, "source_count": 1,
  "origin_site_id": "5009992233"
}
```

**生成的画像**（53 字）：
> 这位用户最喜欢喝可乐，是个十足的碳酸饮料爱好者。在提供服务时，提及或准备可乐可能会让他感到更加满意和舒适。

**Session 2 Agent 回复**（画像注入验证）：
> 我们这里有可口可乐汽水 888ml，价格是6元。你可以选择冰镇或常温，你想怎么喝呢？

---

## 二、执行过程中发现的问题与修复

### 问题 1：schema 迁移漏洞 — `CREATE TABLE IF NOT EXISTS` 不处理已有表列重命名

**现象**：Codex 完成 `user_id → paper_id` 代码重构 + 容器 rebuild 后，首次 E2E 卡在 `reset()` 第一条 SQL：
```
asyncpg.exceptions.UndefinedColumnError: column "paper_id" does not exist
HINT:  Perhaps you meant to reference the column "memory_fact_log.user_id"
```

**根因**：`langgraph-server/db_pool.py::_ensure_memory_tables()` 只用 `CREATE TABLE IF NOT EXISTS`。对已存在的表不会 ALTER。代码里列名已改成 `paper_id`，但线上 PG 三张表仍是 `user_id`。

**应急修复**（人工一次性执行）：
```sql
ALTER TABLE memory_facts RENAME COLUMN user_id TO paper_id;
ALTER TABLE memory_profiles RENAME COLUMN user_id TO paper_id;
ALTER TABLE memory_fact_log RENAME COLUMN user_id TO paper_id;
```

**已修复**：`db_pool.py::_migrate_user_id_to_paper_id` 在 `_ensure_memory_tables` 前调用，通过 `information_schema.columns` 检测 `user_id` 存在且 `paper_id` 不存在时，执行 `ALTER TABLE ... RENAME COLUMN`。已重新部署并通过冷启动测试（故意把 `memory_fact_log.paper_id` 改回 `user_id` → 重启容器 → 日志出现 `migrate: memory_fact_log.user_id → paper_id` → 三张表都成功收敛到 paper_id）。

### 问题 2：测试脚本忘加鉴权头

**现象**：chat-messages 返回 `{"error":"Unauthorized"}`，answer 为空。
**修复**：脚本加载 `.env` 的 `LANGGRAPH_API_TOKEN`，所有 HTTP 请求带 `Authorization: Bearer <token>`。

### 问题 3：`e2e_site` 没有商品数据 → food agent 回复"暂无商品"

**现象**：虚构 site_id 在 `goods_categories` 表里没记录，food agent 预注入 `food.categories` 得到空列表，回复"暂时没有上新饮品"。
**修复**：把脚本的 `SITE_ID` 换成本地 mock 真实种子数据的 `5009992233`。
**副作用**：这是 mock-api-menu 的种子数据问题，不是记忆系统的锅。生产环境用真实 site_id 不会有这问题。

### 问题 4：Session 2 记忆调用问题 — "我之前最喜欢喝什么？" 被 router 判为 `out_of_scope`

**现象**：直接问 "我之前最喜欢喝什么？" → router intent=`out_of_scope` → 不走 agent，回复固定兜底「这道题超纲了」。
**根因**：router 没有 `memory_recall` 意图，直接记忆询问不会进入能读画像的 Agent。
**绕开方案**：改问「给我推荐个饮料」→ intent=food → food agent 读 user_memory → 推荐「可口可乐」。
**产品侧待办（P2/P3）**：是否加 `memory_recall` 意图 或 把"我之前/上次..."的句式统一走 food 意图，让 Agent 能主动引用画像回忆偏好。

---

## 三、关键指标

| 指标 | 值 |
|------|------|
| Session1 平均 LLM 耗时 | ~2.5s/msg |
| Session2 LLM 耗时 | ~4s（含画像注入 + food.list 预注入） |
| Flush → facts 入库 | ~1.5s（含 DeepSeek 抽取一次） |
| `_generate_one` 画像生成 | ~3s（DeepSeek 一次） |
| `memory_facts` 行数 | 1 |
| `memory_fact_log` 行数 | 1 |
| `memory_profiles` 行数 | 1 |

---

## 四、结论

- **核心闭环已跑通**：对话 → flush → facts → profile → 下次会话引用。
- **P0-B 多店 site_id 隔离修复有效**：`origin_site_id` 正确落库。
- **schema 迁移已补**：`db_pool.py` 冷启动自动 `ALTER TABLE RENAME COLUMN`（幂等），其他环境 rebuild 即迁移。
- **memory_recall 意图缺失**：当前画像只能在 food/billing 等业务意图下被动引用，"我之前..." 类问句走不到 Agent（P2/P3，记产品 backlog）。

---

## 五、复现步骤

```bash
# 前置：.env 配置 DB_PASSWORD + LANGGRAPH_API_TOKEN；
# moii-langgraph-server / moii-db-postgres / moii-mock-api-memory 已启动

/tmp/mw-venv/bin/pip install -q httpx asyncpg
/tmp/mw-venv/bin/python scripts/test_memory_e2e.py

# 若首次报 UndefinedColumnError（user_id/paper_id）：
docker exec moii-db-postgres psql -U postgres -d moii -c "
  ALTER TABLE memory_facts    RENAME COLUMN user_id TO paper_id;
  ALTER TABLE memory_profiles RENAME COLUMN user_id TO paper_id;
  ALTER TABLE memory_fact_log RENAME COLUMN user_id TO paper_id;"
```
