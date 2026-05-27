# MOII 故障定位 SOP

**Task**: MOII-273
**版本**: v1.0 (2026-05-26)
**适用**: 线上出错时 dev team 快速定位（5 min 内拿到根因方向）

## 1. 五分钟分诊（FAST triage）

按"用户报障"或"alert 触发"后 5 min 内做完：

| 步骤 | 命令 / URL | 目标 |
|---|---|---|
| 1. 健康检查 | `curl -fsS http://localhost:8100/health` | 服务是否 up |
| 2. 容器状态 | `docker ps --format "{{.Names}}\t{{.Status}}"` | 哪个容器异常 |
| 3. 资源 | `docker stats --no-stream` | CPU/mem 是否打满 |
| 4. 最新错误 log | `docker logs moii-langgraph-moii --tail 100 \| grep -iE "error\|exception\|traceback"` | 最近 trace |
| 5. langfuse trace | https://langfuse.internal/project/moii/traces | 找异常 conversation_id |

## 2. 主诊断面板

### 2.1 Langfuse（LLM 调用追踪）

URL: `http://langfuse:3000`（内网） / 公网域名（待运营定）

**何时用**：
- LLM 超时 / 输出异常 / cost 异常
- 路由错乱（router 命中错 intent）
- 工具调用失败

**关键视图**：
- **Traces**：按时间倒序，错误 trace 红色标记
- **Sessions**：按 conversation_id 聚合，看多轮上下文
- **Generations**：单次 LLM 调用 input/output/latency/cost

**搜索过滤**：
- `metadata.intent = "fault"` 找特定 intent
- `latency > 5000` 找慢请求
- `error != null` 找失败

### 2.2 容器日志（应用层 ERROR / WARNING）

```bash
# 全部 ERROR（最近 200 行）
docker logs moii-langgraph-moii --tail 200 2>&1 | grep -iE "ERROR|CRITICAL"

# 特定模块（如 reverse_training）
docker logs moii-langgraph-moii --tail 500 2>&1 | grep "reverse_training"

# 时间范围（最近 5 分钟）
docker logs --since 5m moii-langgraph-moii 2>&1 | tail -100

# 跟随 (follow)
docker logs -f moii-langgraph-moii
```

**常见 ERROR 模式**：

| log 关键字 | 根因方向 | 处理 |
|---|---|---|
| `Connection refused` / `ConnectError` | 上游 API 挂 / 容器 down | 检查 §3 上游容器 |
| `pool exhausted` | DB 连接池满 | 重启或调大 pool_size |
| `Redis ConnectionError` | Redis 容器异常 | `docker restart moii-redis-1` |
| `LLM timeout` | DeepSeek API 慢 / 网络 | 看 langfuse trace 确认 / 回退本地 ollama |
| `OOMKilled` | 容器内存超限 | 调 docker-compose memory limit |
| `circuit_breaker opened` | 上游连续失败触发熔断 | 等 30s 自愈或手 reset |

### 2.3 Postgres（DB 异常）

```bash
# 连接数
docker exec moii-db-postgres psql -U postgres -d moii -c \
  "SELECT count(*), state FROM pg_stat_activity GROUP BY state;"

# 慢查询（执行 > 1s）
docker exec moii-db-postgres psql -U postgres -d moii -c \
  "SELECT pid, now()-query_start as duration, query FROM pg_stat_activity WHERE state='active' AND now()-query_start > interval '1 second';"

# 锁表
docker exec moii-db-postgres psql -U postgres -d moii -c \
  "SELECT relation::regclass, mode, granted FROM pg_locks WHERE NOT granted;"
```

### 2.4 Redis（缓存 / intent_cache 异常）

```bash
# 总 key 数
docker exec moii-redis-1 redis-cli dbsize

# intent_cache 大小
docker exec moii-redis-1 redis-cli --scan --pattern "moii:router:kw_cache*" | wc -l

# 看具体 key 内容
docker exec moii-redis-1 redis-cli hgetall moii:router:kw_cache

# 内存占用
docker exec moii-redis-1 redis-cli info memory | grep used_memory_human
```

## 3. 上游依赖排查

| 容器 | 健康端点 | 异常时 |
|---|---|---|
| moii-langgraph-moii | `:8100/health` | restart `docker restart moii-langgraph-moii` |
| moii-langgraph-bot8p | `:8200/health` | 同上 |
| moii-db-postgres | `pg_isready -U postgres` | 重启慎重，先查锁表 |
| moii-redis-1 | `redis-cli ping` | restart 安全（缓存丢失可重建）|
| moii-lightrag | `:9621/health` | 影响 RAG / faq，restart |
| moii-livekit | `:7880/health` | 影响语音通道 |
| moii-langfuse | `:3000/api/public/health` | observability 自身，不影响主链路 |

## 4. 故障模式 → 修复速查

### 4.1 全站 5xx

1. langgraph-moii `docker logs --tail 100` 找 traceback
2. 若 DB / Redis 连不上 → restart 对应容器
3. 若 LLM provider 故障 → 切 ollama fallback：env `LLM_PREFER=ollama` + restart
4. 若是 import / startup error → revert 到上一版（参考 `MOII_回滚_SOP.md` §3.1）

### 4.2 部分 intent 异常（如 game 总挂）

1. langfuse 过滤 `intent=game` 看 trace
2. 检查 skill_loader：`docker exec moii-langgraph-moii python -c "from engine.skill_loader import list_skills; print(list_skills())"`
3. 单点降级关该 skill（参考 `MOII_回滚_SOP.md` §3.3）

### 4.3 内存增长（leak）

1. `docker stats moii-langgraph-moii` 看 mem usage 趋势
2. 触发 GC：进程内无法，**重启**容器是最稳的（一周一次 cron 重启可接受）
3. 真 leak：langfuse trace 找异常长 session / 大 LLM input，缩减

### 4.4 chat-messages 超时

1. langfuse 看具体 trace 看哪段慢
2. RAG 慢：lightrag 重启
3. LLM 慢：DeepSeek 端 / 网络问题 → ollama fallback
4. router 卡：intent_cache 异常 → Redis restart

## 5. 已知非问题

以下日志虽然刷屏但**不是错误**：

- `WARNING ACTION_SCRIPT_ENABLED=false，auto YAML 降级 guided` — 配置默认值提示
- `WARNING GUIDANCE_ENABLED=false，fault 走旧 skill` — 默认未启 FSM
- `INFO 从 Redis 加载 N 条关键词缓存` — 启动正常
- `opentelemetry.exporter Failed to export span batch` — Langfuse 异步 export 超时，不影响主链路

## 6. Postmortem 模板

故障复盘文件落到 `docs/incidents/INCIDENT-<YYYY-MM-DD>-<short>.md`：

```markdown
# INCIDENT-<date>-<short>

**时间**：YYYY-MM-DD HH:MM ~ HH:MM (UTC+8)
**影响范围**：全量 / 部分（具体 intent / 用户群）
**触发**：<PR# / 部署 / 上游 dep / 流量陡增 / 资源耗尽>
**报障方式**：用户反馈 / 监控 / dev 抽查

## 时间线

| 时间 | 操作 / 现象 |
|---|---|
| 14:23 | 用户 X 反馈 chat 不回 |
| 14:25 | dev 看 langfuse 发现错误率 12% |
| 14:30 | 灰度回退 5% |
| 14:35 | 错误率归零 |

## 根因

<具体到代码 line / 配置 / 依赖>

## 修复

- 短期：<已做的临时措施>
- 长期：<根因修复 PR / 防回归测试>

## 防回归

- [ ] 加 e2e 测试覆盖这个场景
- [ ] alert 规则补充（若 langfuse / log 监控漏了）
- [ ] SOP 更新（这套故障定位 SOP 缺啥补啥）
```

## 7. 联署签字

| 角色 | 姓名 | 签字 | 日期 |
|---|---|---|---|
| 故障定位负责人 | 邓晖 | _____________ | _____________ |
| 复审 | 陈洪印 | _____________ | _____________ |
| Owner | Michael | _____________ | _____________ |
