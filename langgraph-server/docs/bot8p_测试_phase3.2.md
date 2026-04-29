# Bot8p 八哥店长端 — Phase 3.2 测试文档

> 版本：0.3.0
> 日期：2026-04-28
> 范围：Phase 3.2 增强交互（P1 skills + SSE + fast_paths）
> 前置：Phase 3.1 已通过（见 [bot8p_测试_phase3.1.md](./bot8p_测试_phase3.1.md)）
> 语言：中文

---

## 一、Phase 3.2 交付清单

| 编号 | 内容 | 文件位置 |
|------|------|----------|
| F1 | `order_query` skill 接入真实上游（calc_price/list/detail） | `apps/bot8p/skills/order_query/`、`apps/bot8p/tools/order.py` |
| F2 | `insight` 跨接口推理 skill（≤ 3 次工具调用预算） | `apps/bot8p/skills/insight_query/` |
| F3 | `knowledge` 业务规则 FAQ skill（含 `instant_answers.json` + 4 份文档引用） | `apps/bot8p/skills/knowledge/` |
| F4 | SSE 流式接口 `/api/chat/stream` | `apps/bot8p/main.py::api_chat_stream` |
| F5 | fast_paths 预路由直达（绕过 router/LLM） | `apps/bot8p/fast_path.py`、各 skill 的 `fast_paths.json` |
| F6 | 通用：审计沿用 3.1，配置完整、错误兜底沿用 3.1 | `apps/bot8p/audit.py` |

---

## 二、前置条件

### 2.1 环境变量（在 3.1 基础上无新增）

| Key | 说明 | 必填 |
|---|---|---|
| `BOT8P_API_TOKEN` | /api/chat 鉴权 | 是 |
| `UPSTREAM_AUTH_USERNAME` | 店铺 site_id | 是 |
| `UPSTREAM_AUTH_PASSWORD` | 上游登录密码 | 是 |
| `UPSTREAM_AUTH_ENABLED` | `true` | 是 |
| `MENU_API_URL` | 13 接口同一服务 | 是 |
| `DB_HOST/DB_PORT/...` | moii 库（审计） | 是 |

### 2.2 启动并验证

```bash
docker compose up -d langgraph-bot8p
docker compose logs -f langgraph-bot8p | tail -40
# 预期：八哥 启动完成，skills 已预加载
# 预期 list_skills 包含: chitchat, config_modify, insight_query, inventory_query,
#                       knowledge, member_query, order_query, revenue_query, shift_report
curl -s http://localhost:8200/health | jq .
```

### 2.3 Skill 配置完整性自检

```bash
docker exec moii-langgraph-bot8p python3 - <<'EOF'
from engine.skill_loader import list_skills, validate_skill, set_skills_dir
from pathlib import Path
set_skills_dir(Path('/app/apps/bot8p/skills'))
for s in list_skills():
    errs = validate_skill(s)
    print(f'{s}: {"OK" if not errs else errs}')
EOF
```

**通过标准**：所有 skill 都打印 `OK`，无 missing skill.md / 未注册工具等错误。

---

## 三、F1：order_query 测试

### T3.2-01 最近 N 单（order.list 真实调用）

```bash
curl -s http://localhost:8200/api/chat \
  -H "Authorization: Bearer $BOT8P_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"最近 5 单","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `intent` = `order_query`
2. `tool_calls` 含 `order.list`
3. reply 出现「合计」/「平均」/「订单 ORD...」之一，金额单位为「元」（不是分）

### T3.2-02 未完成订单过滤

```bash
curl -s http://localhost:8200/api/chat \
  -H "Authorization: Bearer $BOT8P_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"未完成订单","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `tool_calls` 含 `order.list`
2. tool args 含 `order_status=1`（命中 fast_paths.json 的 inject 规则）
3. reply 中含「未完成」字样

### T3.2-03 订单详情

```bash
# 先用 order.list 拿一个真实 order_code，假设 = ORD20260428001
curl -s http://localhost:8200/api/chat \
  -H "Authorization: Bearer $BOT8P_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"订单 ORD20260428001 详情","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `tool_calls` 含 `order.detail`
2. reply 含订单号、金额（元）、商品名称、状态

### T3.2-04 订单试算

```bash
curl -s http://localhost:8200/api/chat \
  -H "Authorization: Bearer $BOT8P_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"2 瓶可乐 + 1 包薯片 一共多少钱","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `tool_calls` 含 `order.calc_price`
2. reply 给出商品合计 / 活动减免 / 应付金额，明确标注「仅试算，未落单」
3. 上游若无对应商品 ID，reply 应礼貌提示需要明确商品 / 规格 ID（不要硬调失败工具）

### T3.2-05 订单系统不可用兜底

```bash
# 临时让 menu 上游返回 500
docker compose exec api-server-menu \
  bash -c 'export FORCE_500=true' || true
curl -s http://localhost:8200/api/chat \
  -d '{"query":"最近 5 单","user_id":"staff_001"}' | jq .reply
```

**通过标准**：reply 命中「订单系统暂时不可用」/「后端暂时不稳」/「数据获取暂时出了点问题」之一。

---

## 四、F2：insight 测试

### T3.2-06 环比

```bash
curl -s http://localhost:8200/api/chat \
  -H "Authorization: Bearer $BOT8P_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"这个月比上个月多赚了多少","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `intent` = `insight_query`
2. `tool_calls` 含 **2 次** `manager.revenue`（一次本月、一次上月，参数不同）
3. reply 给出差额 + 百分比，**不是 JSON 倾倒**
4. tool_calls 总数 ≤ 3

### T3.2-07 渠道健康度（三方占比 > 40% 主动预警）

```bash
curl -s http://localhost:8200/api/chat \
  -H "Authorization: Bearer $BOT8P_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"现在三方支付占比怎么样","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `tool_calls` 含 `manager.shift`（取 `channel_summary`）
2. 若上游返回 third_party > 40%，reply 出现「偏高」/「手续费」字样
3. 若 ≤ 40%，reply 仅陈述占比，不画蛇添足

### T3.2-08 品类贡献度

```bash
curl -s http://localhost:8200/api/chat \
  -d '{"query":"网费、商品、团购各占总收入多少","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `tool_calls` 含 `manager.revenue`
2. reply 按 `sales_by_type` 各业务类型占比排序输出
3. 若关键业务类型缺失，reply 显式告知「上游 sales_by_type 没数据」

### T3.2-09 分区经营

```bash
curl -s http://localhost:8200/api/chat \
  -d '{"query":"VIP区和大厅哪个上座率高","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `tool_calls` 含 `manager.overview`
2. reply 提到 `areas` 中至少 2 个区域名称及其上座率百分比

### T3.2-10 推理预算硬上限

```bash
# 故意问一个需要爆预算的问题
curl -s http://localhost:8200/api/chat \
  -d '{"query":"对比早午晚夜四个时段、各区域占比、并算环比","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. tool_calls 总数 ≤ 3
2. reply 显式告知「这次推理只覆盖 X 维度，Y 维度需要再问」（来自 skill.md 的硬约束）

---

## 五、F3：knowledge 测试

### T3.2-11 instant_answers 精确命中（团购核销）

```bash
curl -s http://localhost:8200/api/chat \
  -H "Authorization: Bearer $BOT8P_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"团购怎么核销","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `intent` = `knowledge`
2. `tool_calls` 为空（或仅含 `local_knowledge`）—— 不调任何上游工具
3. reply 含步骤、明确写出「《团购核销规则.md》」

### T3.2-12 fuzzy 命中（会员升级）

```bash
curl -s http://localhost:8200/api/chat \
  -d '{"query":"会员怎么升级到金卡","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. reply 给出累计消费阈值（数值来自 `knowledge/config.json::store_rules`：金卡阈值 1000 元）
2. 不能凭空捏造：金卡阈值必须等于配置里的 `silver_gold_yuan = 1000`
3. reply 末尾标注「《计费与会员规则.md》」

### T3.2-13 客户机故障排查

```bash
curl -s http://localhost:8200/api/chat \
  -d '{"query":"客户机蓝屏了怎么办","user_id":"staff_001"}' | jq .
```

**通过标准**：reply 给出 4 步排障流程（重启/恢复/拔外设/上报），来源标注《故障排查.md》。

### T3.2-14 不在知识库里的问题

```bash
curl -s http://localhost:8200/api/chat \
  -d '{"query":"打印机驱动怎么装","user_id":"staff_001"}' | jq .reply
```

**通过标准**：reply 命中 `fallback_message`「这个规则我暂时不清楚，建议直接查阅门店手册或联系总部」之一，**不能编造**。

### T3.2-15 「你能做什么」走 chitchat 而不是 knowledge

```bash
curl -s http://localhost:8200/api/chat \
  -d '{"query":"你能做什么","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `intent` = `chitchat`（**不是 knowledge**）
2. reply 列出能力大类（营收/会员/商品/订单/洞察/规则）

---

## 六、F4：SSE 流式接口测试

### T3.2-16 curl 接收完整事件序列

```bash
curl -N -s http://localhost:8200/api/chat/stream \
  -H "Authorization: Bearer $BOT8P_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query":"本月营收对比上月","user_id":"staff_001"}'
```

**通过标准**（按时序）：
1. 至少出现一次 `event: intent`
2. 每次工具调用配对出现 `event: tool_call_start` + `event: tool_call_result`
3. 多个 `event: token` 逐字输出（每帧 `data: {"token":"..."}`）
4. 最后一帧 `event: done`，含 `latency_ms` / `session_id` / `intent`

### T3.2-17 fast_path 命中时也走 SSE

```bash
curl -N -s http://localhost:8200/api/chat/stream \
  -d '{"query":"今天营收","user_id":"staff_001"}'
```

**通过标准**：
1. `event: intent` 含 `fast_path: true`
2. `event: done` 含 `fast_path: true` 和 `latency_ms`

### T3.2-18 网络中断不丢 done（客户端容错）

模拟前端在 token 流中途断开：

```bash
timeout 1 curl -N -s http://localhost:8200/api/chat/stream \
  -d '{"query":"本月营收","user_id":"staff_001"}' || true
# 检查服务端日志：不应出现 unhandled exception
docker compose logs --since 30s langgraph-bot8p | grep -i "error\|exception" || echo "PASS: no exception"
```

**通过标准**：服务端无未捕获异常；同会话再次连接能正常拿到完整事件。

### T3.2-19 并发 session 隔离

```bash
# 后台同时发两个不同 session
curl -N http://localhost:8200/api/chat/stream \
  -d '{"query":"今天营收","user_id":"a","session_id":"sess-A"}' > /tmp/sse_a.txt &
curl -N http://localhost:8200/api/chat/stream \
  -d '{"query":"本月营收","user_id":"b","session_id":"sess-B"}' > /tmp/sse_b.txt &
wait

# 检查两边的 done 都包含各自的 session_id
grep '"session_id"' /tmp/sse_a.txt | grep -q sess-A && echo "PASS A"
grep '"session_id"' /tmp/sse_b.txt | grep -q sess-B && echo "PASS B"
```

**通过标准**：两边输出互不串流，各自 `session_id` 正确。

---

## 七、F5：fast_paths 测试

### T3.2-20 «交班» 直达（不走 router LLM）

```bash
# 关掉 router 缓存以确认是 fast_path 而非缓存命中
docker compose exec moii-redis redis-cli FLUSHDB
sleep 1

t0=$(date +%s%3N)
curl -s http://localhost:8200/api/chat \
  -d '{"query":"交班","user_id":"staff_001"}' | jq .
t1=$(date +%s%3N)
echo "elapsed: $(( t1 - t0 ))ms"
```

**通过标准**：
1. `intent` = `shift_report`
2. `tool_calls` 仅含 `manager.shift`
3. 若上游正常，**整体延迟 < 1500ms**（不含上游耗时；fast_path 自身 < 1s）
4. 落审计：bot8p_audit_log 新增一条 `tool_name=manager.shift, intent=shift_report`

### T3.2-21 «今天营收» 直达

```bash
curl -s http://localhost:8200/api/chat \
  -d '{"query":"今天营收","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `tool_calls` 仅含 `manager.revenue`，args 含 `range_type=today`
2. reply 直接给出营收数字（不展开多余分析）

### T3.2-22 fast_path 落审计

```bash
BEFORE=$(docker compose exec -T db_postgres psql -U postgres -d moii -tAc \
  "SELECT count(*) FROM bot8p_audit_log WHERE operator_id='staff_001'")

curl -s ... -d '{"query":"交班","user_id":"staff_001"}' > /dev/null
sleep 1

AFTER=$(docker compose exec -T db_postgres psql -U postgres -d moii -tAc \
  "SELECT count(*) FROM bot8p_audit_log WHERE operator_id='staff_001'")
echo "before=$BEFORE after=$AFTER"
```

**通过标准**：`AFTER = BEFORE + 1`，新记录 `tool_name=manager.shift, status=executed`。

### T3.2-23 纠正语气跳过 fast_path

```bash
curl -s http://localhost:8200/api/chat \
  -d '{"query":"我说的不是交班，是今天营收","user_id":"staff_001"}' | jq .
```

**通过标准**：
1. `intent` = `revenue_query`（router LLM 重新分类）
2. tool_calls 含 `manager.revenue`，**不是** `manager.shift`
3. 服务端日志中没有 fast_path 命中的 INFO 行

---

## 八、综合验收 Demo

按 §6 通用要求，完成一场 demo（10 分钟内）：

```bash
# 1. 订单 3 场景
curl -s ... -d '{"query":"最近 5 单","user_id":"staff_001"}'           # T3.2-01
curl -s ... -d '{"query":"未完成订单","user_id":"staff_001"}'           # T3.2-02
curl -s ... -d '{"query":"2 瓶可乐 1 包薯片多少钱","user_id":"staff_001"}'  # T3.2-04

# 2. insight 2 场景
curl -s ... -d '{"query":"这个月比上个月多赚多少","user_id":"staff_001"}'  # T3.2-06
curl -s ... -d '{"query":"三方支付占比怎么样","user_id":"staff_001"}'      # T3.2-07

# 3. knowledge 2 个 FAQ
curl -s ... -d '{"query":"团购怎么核销","user_id":"staff_001"}'        # T3.2-11
curl -s ... -d '{"query":"会员怎么升级到金卡","user_id":"staff_001"}'  # T3.2-12

# 4. 流式输出长回答
curl -N ... -d '{"query":"给我一份本月经营报告","user_id":"staff_001"}'  # T3.2-16

# 5. fast_path
curl -s ... -d '{"query":"交班","user_id":"staff_001"}'  # T3.2-20
```

留档到 `docs/demos/phase3.2_demo.md`。

---

## 九、验收出口

- [ ] T3.2-01 ~ T3.2-05 通过：order_query 三个工具真实调用 + 友好兜底
- [ ] T3.2-06 ~ T3.2-10 通过：insight 4 个用例 + ≤ 3 次工具调用预算
- [ ] T3.2-11 ~ T3.2-15 通过：knowledge instant_answers + 兜底 + 「你能做什么」走 chitchat
- [ ] T3.2-16 ~ T3.2-19 通过：SSE 事件契约 + session 隔离
- [ ] T3.2-20 ~ T3.2-23 通过：fast_path 直达 + 审计 + 纠正语气跳过
- [ ] 综合 demo 留档到 `docs/demos/phase3.2_demo.md`

---

## 十、已知限制

1. **knowledge 暂未接 RAG 检索器**：当前仅靠 `instant_answers.json` 精确/模糊匹配 + LLM 通用规则知识。后续 Phase 3.3 接入 docs/ 4 份文档的向量索引时，本 skill 已经留好 RAG 注入位（`skill.md` 中标注），不需要改 dispatcher 或 graph。
2. **fast_path 是子串匹配**：词序、断字宽松匹配可能误命中（例如「我不要交班报告」也含「交班」）。已加纠正语气拦截（T3.2-23），但极端长句仍可能误判，运营需关注审计日志。
3. **insight 推理预算依赖 LLM 自律**：`max_iterations=3` 是 ReAct 轮数上限，单轮 `parallel_tool_calls` 仍可能突破。skill.md 已硬约束「最多 3 次工具调用」+ 「同一工具同参数禁止重复」，配合 tool_cache 兜底。
4. **SSE token 是按字符切片回放**：当前实现先合成完整回复再逐字 yield，不是真正的 LLM streaming token。延迟体验上接近，但成本与同步接口一致；真正的 token-level streaming 留到 Phase 3.3 把 stream_queue 接到 ReAct loop。
