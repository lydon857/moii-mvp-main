# MOII 回滚 SOP

**Task**: MOII-273
**版本**: v1.0 (2026-05-26)
**触发场景**: 灰度发现错误率 > 1% / p95 > 5s / 严重用户投诉 / OOM 重启 > 2 次

## 1. 紧急回滚决策树

```
线上异常发现
  ├─ 错误率 > 5% / 完全不可用      → 立即全量回滚（§3.1 快速回滚）
  ├─ 错误率 1-5% / 偶发            → 灰度回到 5%（§3.2 灰度回退）
  └─ 单 intent 异常（如 game 挂）  → 临时关该 skill（§3.3 单点降级）
```

## 2. 回滚前必做（30s 内）

- [ ] **截 langfuse trace**：找到当前错误最频繁的 conversation_id 至少 3 个
- [ ] **dump docker logs**：`docker logs <container> --tail 500 > /tmp/incident-<ts>.log`
- [ ] **截 docker stats**：`docker stats --no-stream > /tmp/stats-<ts>.txt`
- [ ] **通知 owner**：飞书私信邓晖（@MouXiaoJun）+ 陈洪印（@feiyu9090）

## 3. 回滚操作

### 3.1 快速回滚（全量切回上一版）

```bash
cd /srv/moii-mvp

# 查最近 main 历史，找上一个稳定版本
git log --oneline -10 main

# revert 到上一个 commit（保留 PR 历史；不是 reset）
PREV_SHA=$(git log --pretty=format:'%H' -2 main | tail -1)
git checkout $PREV_SHA

# 重新 build + 启动
docker compose build langgraph-moii
docker compose up -d --no-deps langgraph-moii

# 验证
curl -fsS http://localhost:8100/health
```

**注意**：
- 不要直接 `git reset --hard` main — 会破坏远端历史
- revert 到 commit 是 detached HEAD，**部署完后**回到 main 跑 `git checkout main` 防 PR push 误操作

### 3.2 灰度回退到 5%

如果发现率 1-5%（非全量阻塞），不全量回滚，只缩灰度比例：

```bash
# nginx upstream 权重调整（具体路径按部署）
vim /srv/moii-mvp/infra/nginx/upstream.conf

# 把新版本权重从 50/100 改回 5
# 改完 reload
docker exec moii-nginx-1 nginx -s reload

# 观察 30min 错误率是否归零
```

### 3.3 单点降级（关某 skill）

如果某 intent / skill 异常，**不动全量**，只关该 skill：

```bash
# 例：game skill 异常
# 在 .env 加 disable 标志（具体看 skill_loader 支持的 flag）
echo "GAME_SKILL_DISABLED=true" >> .env

# restart langgraph-moii
docker compose restart langgraph-moii

# 观察：dispatcher 路由到 game intent 时应该走 fallback（faq）
```

或临时移除 skill 目录：

```bash
docker exec moii-langgraph-moii mv /app/apps/moii/skills/game /tmp/skills-game-backup
docker compose restart langgraph-moii
```

恢复时把目录 mv 回来。

## 4. DB rollback（schema 变更回滚）

若部署引入了破坏性 schema 变更（如 DROP COLUMN）需要回滚：

```bash
# 0. 立即停止应用层写入
docker stop moii-langgraph-moii moii-langgraph-bot8p

# 1. 从最近 pg_dump 恢复（前置：部署前已 dump！）
gunzip -c /var/backups/moii-<date>.sql.gz | \
  docker exec -i moii-db-postgres psql -U postgres -d moii_restore

# 2. 验证关键表（langgraph_sessions / memory_facts / users / ...）
docker exec moii-db-postgres psql -U postgres -d moii_restore -c "\dt"

# 3. swap 数据库（按部署架构，可能需 stop / rename / start）
docker exec moii-db-postgres psql -U postgres -c "ALTER DATABASE moii RENAME TO moii_broken;"
docker exec moii-db-postgres psql -U postgres -c "ALTER DATABASE moii_restore RENAME TO moii;"

# 4. restart 应用
docker compose start langgraph-moii langgraph-bot8p
```

**事前预防**：所有破坏性 DDL（DROP / ALTER without ADD）**必须先 deprecate 一个版本**，下个版本才删。当前 langgraph_sessions / memory_facts 用 IF NOT EXISTS + ADD COLUMN，**没有破坏性变更，可直接回滚代码不动 DB**。

## 5. 回滚后处理

- [ ] **复盘文档**：`docs/incidents/INCIDENT-<date>.md`，含时间线 / 触发原因 / 影响范围 / 修复动作
- [ ] **bug 单**：rd.sdtads.com 建 P0 task，挂触发 PR
- [ ] **review 补强**：bug 修完的 PR 必须含 e2e 回归测试，防同类问题二次出现
- [ ] **postmortem 会**：48h 内 5 人会议（邓晖 / 陈洪印 / Michael / owner / 触发 PR author）

## 6. 联署签字

| 角色 | 姓名 | 签字 | 日期 |
|---|---|---|---|
| 回滚执行人 | 邓晖 | _____________ | _____________ |
| 复审 reviewer | 陈洪印 | _____________ | _____________ |
| Owner 确认 | Michael | _____________ | _____________ |
