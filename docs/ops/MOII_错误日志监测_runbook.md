# MOII 错误日志监测 runbook

**Task**: MOII-271
**版本**: v1.0 (2026-05-26)
**适用**: dev team 日常巡检 + 灰度 / 24h 压测期 / 月底验收期

## 1. 监测方案（owner 2026-05-26 决策）

v1.0 不引入 Loki/Promtail/Grafana 容器，**复用现成 langfuse + docker logs** 做错误日志聚合：

- **LLM 链路错误 / 慢请求**：langfuse trace（已部署）
- **应用层 ERROR / 容器异常**：`docker logs <container>` + grep
- **DB / Redis 异常**：容器内 `psql` / `redis-cli` 直接查
- **alert 推送**：v1.0 不接 IM webhook（飞书 / 企微 / Slack）。dev team 巡检主动查 dashboard，触发条件写入 runbook 由 oncall 按表执行

v1.1 再评估 IM 通道接入。

## 2. 4 个监测信号

任一指标超阈值 → 走 `MOII_故障定位_SOP.md` §4 故障模式查找根因。

### 2.1 错误率（5 min 滑窗）

**阈值**：`> 1%`

**查询**：

```bash
# langfuse trace（推荐）
# UI: http://langfuse:3000 → Traces → 时间筛 5 min → filter "level=ERROR"
# 计算：(error_trace_count / total_trace_count) * 100

# 或 docker logs 估算（dev team 快速看）
docker logs moii-langgraph-moii --since 5m 2>&1 \
  | grep -cE "ERROR|Exception|Traceback" \
  || true
docker logs moii-langgraph-moii --since 5m 2>&1 \
  | grep -cE "POST /v1/chat-messages" \
  || true
# 比值 > 0.01 = 超阈值
```

**dev 处理**：触发时先看 `MOII_故障定位_SOP.md` §2.2 ERROR 模式表。

### 2.2 LLM 超时（1 min 窗）

**阈值**：`> 10 次 / min`

**查询**：

```bash
# langfuse: filter "latency > 30000" (30s) AND time_window=1m
# 或 docker logs：
docker logs moii-langgraph-moii --since 1m 2>&1 \
  | grep -cE "LLM timeout|llm_timeout|deepseek.*timeout|httpx.*ReadTimeout" \
  || true
```

**dev 处理**：
1. 看 DeepSeek API 状态：https://api.deepseek.com/status
2. 切 ollama fallback：`echo "LLM_PREFER=ollama" >> .env && docker compose restart langgraph-moii`
3. 持续 > 30 min 上报 owner

### 2.3 DB 连接池满

**阈值**：active 连接 ≥ `max_connections * 0.9`

**查询**：

```bash
docker exec moii-db-postgres psql -U postgres -d moii -c \
  "SELECT count(*) FILTER (WHERE state='active') AS active, \
          count(*) AS total, \
          current_setting('max_connections')::int AS max_conn \
   FROM pg_stat_activity;"
```

**dev 处理**：
1. 找慢查询：`pg_stat_activity WHERE state='active' AND now()-query_start > '1s'` 找锁源
2. 调 docker-compose `langgraph-moii` env：`SQLALCHEMY_POOL_SIZE` + `SQLALCHEMY_MAX_OVERFLOW`
3. 必要时 restart：`docker compose restart langgraph-moii`

### 2.4 Redis 失效

**阈值**：连续 3 次 `redis-cli ping` 不返回 PONG / `INFO replication` connected_slaves 异常

**查询**：

```bash
docker exec moii-redis-1 redis-cli ping
docker exec moii-redis-1 redis-cli info memory | grep used_memory_human
docker exec moii-redis-1 redis-cli dbsize
```

**dev 处理**：
1. 容器存活：`docker ps | grep redis`
2. 内存满：调 `maxmemory` + `maxmemory-policy allkeys-lru`
3. 直接 restart（缓存丢失可重建）：`docker restart moii-redis-1`

## 3. 巡检节奏

| 时段 | 频率 | 方式 |
|---|---|---|
| 日常 dev | 早 / 午 / 晚 各 1 次 | `./scripts/monitor_error_signals.sh` 跑一次拍照存档 |
| 灰度发布期（参考 `MOII_灰度发布_ops_checklist.md`）| 每 10 min | 同上 + 看 langfuse traces 红色行 |
| 24h 压测期（MOII-272）| 每 30 min | 监测脚本 + 看 `volumes/stress/<ts>/results.jsonl` 滚动尾部 |
| 月底验收期（5/29-5/31）| 每小时 | 同上 + 异常立即上报 owner |

## 4. 触发本地 log（替代企微 webhook）

dev team 跑监测脚本时，超阈值会在 stdout 标红 + 落 `volumes/monitor/<date>.log`，
oncall 看 dashboard 时按这个 log 顺时间线排查。

```bash
# log 路径
volumes/monitor/2026-05-26.log
# 行格式
[09:23:11] WARN  err_rate=2.3% threshold=1.0%  (5m window, sample=43)
[09:23:11]   ↪ ref: docs/ops/MOII_故障定位_SOP.md §4.1
```

## 5. 不在本 runbook 范围

以下场景**不**走错误监测 runbook，走对应专用 SOP：

| 场景 | 走 |
|---|---|
| 灰度切流量决策 | `MOII_灰度发布_ops_checklist.md` |
| 错误率 > 5% 紧急回滚 | `MOII_回滚_SOP.md` §3.1 |
| 单 intent 异常降级 | `MOII_回滚_SOP.md` §3.3 |
| 部署 / .env / migration | `MOII_部署_SOP.md` |
| 5 min 分诊定位 | `MOII_故障定位_SOP.md` §1 |

## 6. v1.0 → v1.1 follow-up

v1.0 不做但 v1.1 评估：

- alert 接 IM webhook（飞书 / 企微 / Slack）— 跨网络出口需 owner + 法务确认
- Loki / Promtail 容器引入 — 等单节点资源足够后再评估
- alert 阈值自动学习（避免冷启动期误报）
- langfuse 自带 alert / webhook 配置（5/27+ 评估）

## 7. 联署签字

| 角色 | 姓名 | 签字 | 日期 |
|---|---|---|---|
| 监测方案负责人 | 邓晖 | _____________ | _____________ |
| 复审 | 陈洪印 | _____________ | _____________ |
| Owner 确认 | Michael | _____________ | _____________ |
