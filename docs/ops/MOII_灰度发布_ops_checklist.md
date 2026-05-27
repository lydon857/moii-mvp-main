# MOII 灰度发布 ops checklist

**Task**: MOII-273
**版本**: v1.0 (2026-05-26)
**触发**: 任一非紧急 hotfix 部署

## 使用方式

复制本文件到 `docs/releases/RELEASE-<YYYY-MM-DD>-<sha>.md`，逐项打勾。归档到 git 留痕。

## 发布信息

| 字段 | 值 |
|---|---|
| 发布日期 | YYYY-MM-DD |
| 主 commit SHA | _____________ |
| 涉及 PR | #_____ #_____ ... |
| task | task:MOII-_____ |
| 部署负责人 | 邓晖 |
| Reviewer | _____________ |

## Phase 1: 发布前（部署前 24h）

- [ ] **PR 全部合并到 main** + CI 全绿
- [ ] **DB 备份**：`docker exec moii-db-postgres pg_dump -U postgres moii | gzip > /var/backups/moii-$(date +%Y%m%d).sql.gz`
- [ ] **e2e baseline 拉一次**：`./scripts/e2e_baseline.sh` 留作对比
- [ ] **回滚预案过一遍**：参考 `MOII_回滚_SOP.md` 心里有数
- [ ] **运营 / owner 通知**：告知发布窗口（避开高峰）

## Phase 2: 5% 灰度（≥ 30 min）

### 部署

- [ ] 拉新代码：`git pull --ff-only origin main`
- [ ] build + up：`docker compose build langgraph-moii && docker compose up -d --no-deps langgraph-moii`
- [ ] nginx 切 **5% 流量到新版本**（旧版 95%）
- [ ] health check：`curl -fsS http://localhost:8100/health`

### 观察（30 min）

每 10 min 检查一次：

- [ ] **错误率**：langfuse 看新版本 trace，error 占比 < 1%
- [ ] **p95 latency**：< 2s（cold start 除外）
- [ ] **docker logs**：`docker logs moii-langgraph-moii --since 10m | grep -iE "ERROR\|CRITICAL"` 无新 traceback
- [ ] **docker stats**：mem 增长平稳，CPU < 80%
- [ ] **用户反馈**：抽查 conversation_messages 表最近 50 条，无异常长 / 异常 intent
- [ ] **关键路径手测**：4 个 intent（greeting / billing / food / faq）各 curl 一次

5% 通过条件全部满足 → Phase 3。任一项异常 → 立即回滚（`MOII_回滚_SOP.md` §3.1）。

## Phase 3: 50% 灰度（≥ 30 min）

### 切流量

- [ ] nginx 调权重新版本 50% / 旧 50%
- [ ] `docker exec moii-nginx-1 nginx -s reload`

### 观察（同 Phase 2）

- [ ] 错误率 < 1%
- [ ] p95 < 2s
- [ ] 无新 traceback
- [ ] mem / CPU 正常
- [ ] 用户反馈正常
- [ ] 关键路径 4 个 intent OK

通过 → Phase 4。

## Phase 4: 100% 全量（≥ 30 min 监控）

### 切流量

- [ ] nginx 100% 新版本
- [ ] 旧版容器**保留 1h**（出问题快速 swap）

### 观察（同 Phase 2/3）

- [ ] 错误率 < 1%
- [ ] p95 < 2s
- [ ] 无新 traceback
- [ ] mem / CPU 正常

通过 → Phase 5。

## Phase 5: 收尾（部署后 +1h）

- [ ] 移除旧版本容器：`docker rm <old-container>`
- [ ] 移除 image：`docker image prune -f`（注意保留最近 2 个版本备用）
- [ ] 更新 deployment ledger：`docs/releases/RELEASE-<date>-<sha>.md` 归档
- [ ] **联署签字**（本文件下方表格）
- [ ] rd.sdtads.com 任务标 done

## 关键时间点（5/29 月底验收）

| 日期 | 动作 |
|---|---|
| 5/27 | 启动 MOII-272 24h 真模型压测 |
| 5/28 | 拿压测数据填 24h 报告 |
| **5/29** | **邓晖联署月底验收报告（MOII-260）+ 全量上线灰度走完一遍** |
| 5/30 起 | demo 期 daily check（早 / 晚 各跑一次 e2e baseline） |
| 6/15 | demo 上线日 |

## 联署签字

| 角色 | 姓名 | 签字 | 日期 |
|---|---|---|---|
| 灰度执行人 | 邓晖 | _____________ | _____________ |
| 监控复审 | 陈洪印 | _____________ | _____________ |
| Owner 确认 | Michael | _____________ | _____________ |
| 法务 / 合规（如涉用户数据变更） | 肖仕华 | _____________ | _____________ |

## 异常时的快速联系人

| 场景 | 联系 |
|---|---|
| 代码 / dispatcher 异常 | 邓晖 @MouXiaoJun（24h 响应）|
| review 复审 | 陈洪印 @feiyu9090 |
| bot8p 店长端异常 | 唐超 @tckeshuichong |
| 桌宠 / 实体机器人侧 | 何建峰 @asd4040 |
| 业务 / 法务 / 用户投诉 | 肖仕华 @Michael00911 |
