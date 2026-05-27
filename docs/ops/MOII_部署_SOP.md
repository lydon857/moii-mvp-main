# MOII 部署 SOP

**Task**: MOII-273
**版本**: v1.0 (2026-05-26)
**适用**: alpha 上线期（5/29 月底验收 → 6/15 demo 上线）
**Owner**: 邓晖
**Reviewer**: 待联署

## 1. 部署前清单

部署前必须确认完成（任何一项未过 → 暂停部署）：

- [ ] **PR 已合并到 main**（不是从 feature branch 直接部署）
- [ ] **`task:MOII-N` 已挂**（require-task-ref check 绿）
- [ ] **CI 全绿**：pytest moii / bot8p / e2e / import-linter / mypy --strict / reconcile
- [ ] **DB schema 变更已备份**（涉及 ALTER TABLE / CREATE INDEX 时，先 `pg_dump`）
- [ ] **.env 新增 / 改动字段已同步给运维**（如 `NEXT_PUBLIC_SITE_URL` / `CARE_ENABLED` 等）
- [ ] **回滚预案确认**（参考 `MOII_回滚_SOP.md`）

## 2. .env 配置

部署目录：`/srv/moii-mvp/` (生产) / `~/project/8claw/` (dev)

| Key | 说明 | 必填 |
|---|---|---|
| `DB_PASSWORD` | Postgres 密码 | ✅ |
| `UPSTREAM_AUTH_USERNAME` | 8 圈 SaaS site_id | ✅ |
| `UPSTREAM_AUTH_PASSWORD` | 8 圈 SaaS 密码 | ✅ |
| `LANGGRAPH_API_TOKEN` | langgraph-moii API 鉴权 | ✅ |
| `DEEPSEEK_API_KEY` | LLM provider | ✅ |
| `LIVEKIT_API_KEY` | 语音通道 | ✅ |
| `CARE_ENABLED` | 主动关怀开关 | 默认 false |
| `S1_MULTI_POLICY_ENABLED` | 同问异答 | 默认 false |
| `GUIDANCE_ENABLED` | fault guidance FSM | 默认 false |

**绝不入 git**：`.env` / `.env.local` 已在 `.gitignore`，敏感字段（password / api_key）禁止 commit。

## 3. 标准部署流程

### 3.1 拉最新 main

```bash
cd /srv/moii-mvp
git fetch origin
git checkout main
git pull --ff-only origin main   # 确保 fast-forward，无 merge commit
```

### 3.2 数据库 migration

```bash
# 应用层 DDL 自动 ALTER (langgraph_sessions / memory_facts) — 无需手动跑

# 若涉及 postgres-init/ 下 SQL（新表 / 索引），手动执行：
docker exec -i moii-db-postgres psql -U postgres -d moii < postgres-init/<新文件>.sql

# 验证 schema
docker exec moii-db-postgres psql -U postgres -d moii -c "\dt"
```

### 3.3 拉镜像 + 重启服务

```bash
# 全栈重启（首次部署 / 大版本）
docker compose pull           # 拉新 image（仅本仓 build 的 image 跳过）
docker compose build langgraph-moii langgraph-bot8p  # 本地 build
docker compose up -d          # detached 启动 / 更新

# 单服务热更（迭代部署）
docker compose build langgraph-moii
docker compose up -d --no-deps langgraph-moii  # 不重启依赖（DB/Redis 保活）
```

### 3.4 健康检查

```bash
# langgraph-moii
curl -fsS http://localhost:8100/health

# langgraph-bot8p
curl -fsS http://localhost:8200/health  # 端口按实际

# DB
docker exec moii-db-postgres pg_isready -U postgres

# Redis
docker exec moii-redis-1 redis-cli ping
```

任一返非 200 / 非 PONG → 立即查 logs：`docker logs <container> --tail 100`。

### 3.5 烟测（必跑）

```bash
# 关键路径：chat-messages × 4 intent（greeting/billing/food/faq）
LANGGRAPH_API_TOKEN=<token> ./scripts/e2e_baseline.sh
```

观察输出 `docs/baselines/e2e-baseline-<date>.json`：
- `error` count 应为 0
- `latency` 应在合理范围（greeting ~1s / billing ~3s / RAG ~5s）

## 4. 灰度发布 ops checklist

按 `5% → 50% → 100%` 三档，每档观察 **≥30 min**。

### 5% 灰度

- [ ] nginx upstream 加新版本权重 5%（旧版 95%）
- [ ] 观察 langfuse dashboard：错误率 / p95 latency
- [ ] 检查 docker logs：无 ERROR / Traceback
- [ ] **观察 ≥ 30 min 无异常** → 继续 50%

### 50% 灰度

- [ ] nginx 调权重新版本 50% / 旧 50%
- [ ] 观察同上指标 + 用户反馈（chat 历史抽样）
- [ ] **观察 ≥ 30 min 无异常** → 继续 100%

### 100% 全量

- [ ] nginx 切 100% 新版本
- [ ] 旧版本容器保留 1h（出问题快速 revert 见 `MOII_回滚_SOP.md`）
- [ ] **观察 ≥ 30 min** → 移除旧容器

任一档发现：错误率 > 1% / p95 > 5s / 用户投诉 → 立即回滚（见 `MOII_回滚_SOP.md`）。

## 5. 部署后必检

- [ ] `docker ps` 所有 service `healthy`
- [ ] langgraph-moii 启动 log 含 `Uvicorn running on http://0.0.0.0:8100`
- [ ] care_rules 加载日志（如启用）：`care_rules 已注册 N 条规则`
- [ ] 跑一次完整 e2e baseline + 拍照存档（5/29 验收用）

## 6. 联署签字

| 角色 | 姓名 | 签字 | 日期 |
|---|---|---|---|
| 部署负责人 | 邓晖 | _____________ | _____________ |
| 验收 reviewer | 待 owner 指定 | _____________ | _____________ |
| 法务 / 合规（如涉密） | 肖仕华 | _____________ | _____________ |

## 7. 已知约束

- **测试服无 GitHub 账号**：不能注册 self-hosted runner，CI 真模型 e2e 由 dev/owner 手工跑 `scripts/e2e_baseline.sh`
- **alert 推送暂未接 IM**（owner 2026-05-26 决策）：监控信号靠 dev team 主动查 langfuse + docker logs
- **24h 稳定性数据**：依赖 MOII-272 的 24h run（5/27 启动）出报告，部署前需补齐
