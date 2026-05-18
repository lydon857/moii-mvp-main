# LangGraph Agent 优化 — 决策归档与实施清单

> 来源：8轮三方架构评审（架构师 / 怀疑者 / 实施者）
> 归档时间：2026-04-03
> 原始讨论：[agent-optimization-discussion.md](./agent-optimization-discussion.md)（35项决策，890行）

---

## 一、待实施项（按优先级排序）

### P0 — 必须立即修（阻塞性 Bug / 架构方向）

| 决策 | 问题描述 | 文件:行 | 改动量 | 状态 |
|------|---------|--------|--------|------|
| #18 | **fast_path billing 永久失效**：FAST_PATH_RULES 要求 `paper_id`，但 dispatcher context 只传 `card_id`，`ctx.get("paper_id")` 永远 None | `nodes/dispatcher.py:57` + `agents/base.py:75-77` | 1行 alias + 3行 lambda | ❌ 未实施 |
| #33 | **db_pool.py 硬编码 `DB_NAME="pclaw"`**，而 `config.py` 定义 `DB_NAME="dify"`，两个连接池指向不同库，Checkpointer 接入前必须统一 | `db_pool.py` | 1行替换 | ❌ 未实施 |
| #27-phase1 | **Checkpointer 两阶段接入（V3.2 方向要求）**：先用 `InMemorySaver` 验证接口，再切 `AsyncPostgresSaver` | `graph.py` / `main.py` / `dify_compat.py` | ~45行 | ❌ 未实施 |

**#18 精确 diff（4行）：**
```python
# nodes/dispatcher.py 第57-62行，context 字典加 1 行
"paper_id": state.get("card_id", ""),  # 兼容 FAST_PATH_RULES

# agents/base.py FAST_PATH_RULES billing lambda（3行，3条规则各1行）
lambda ctx, msg: {"paper_id": ctx.get("card_id") or ctx.get("paper_id", "")}
```

**#27-phase1 核心代码：**
```python
# main.py lifespan
from langgraph.checkpoint.memory import InMemorySaver
checkpointer = InMemorySaver()
app.state.graph = build_graph().compile(checkpointer=checkpointer)

# dify_compat.py ainvoke/astream 调用处（2处各加1行）
config = {"configurable": {"thread_id": conv_id}}
result = await app.state.graph.ainvoke(state, config=config)
```

---

### P1 — 本 Sprint 完成

| 决策 | 问题描述 | 文件 | 改动量 | 状态 |
|------|---------|------|--------|------|
| #19 | **SSE 断连丢数据**：`save_session` 在生成器末尾，客户端断开则不执行，billing 扣费已发生但 `last_intent` 未持久化 | `state.py` + `dify_compat.py` + `nodes/aggregator.py` | 9行 | ❌ 未实施 |
| #20 | **fault.report 越权**：ReAct 路径下 base.py 未覆盖 fault.* 的 machine_id，用户可报他人机器故障 | `agents/base.py` | 3行 + `_TRUSTED_PARAM_MAP` | ❌ 未实施 |
| #22-24 | **LLM 无超时 + 无熔断**：`ChatOpenAI` 无 timeout，httpx `read_timeout=None`；Ollama 降级路径是死代码 | `llm.py` + `agents/base.py` | ~16行 | ❌ 未实施 |
| #25 | **画像学习污染**：`learn_from_session` 游戏/食物偏好匹配用 `all_text`（含 AI 回复），AI 推荐的游戏被写入用户偏好，形成茧房 | `conversation_store.py:150,161` | 2行替换 | ❌ 未实施 |
| #28 | **LangGraph Store namespace**：`("users", site_id, card_id)` 保守设计（先确认 card_id 唯一性）；Store 做增量，不替换 session_store | `graph.py` + `nodes/intake.py` | ~25行 | ❌ 未实施（依赖 #27-phase2） |
| #30 | **延迟优化**：`MAX_ITERATIONS` 按意图降级 + multi 总时限 4s + router LLM timeout 1.5s | `agents/base.py` + `nodes/dispatcher.py` + `nodes/router.py` | ~15行 | ❌ 未实施 |
| #32 | **langmem 读取侧加意图级 gate**：fast_path / greeting / complaint / clarify / security_denial 跳过语义召回 | `conversation_store.py` / memory_gate（待建） | ~10行 | ❌ 未实施（依赖 #29） |
| #34 | **补 fast_path 命中率 logging**：当前无监控，paper_id bug 存活多久无法知道 | `agents/base.py` / `nodes/router.py` | ~5行 | ❌ 未实施 |

**#25 精确 diff（2行）：**
```python
# conversation_store.py
# 第150行：all_text → human_text
if re.search(pattern, human_text, re.IGNORECASE):  # 原: all_text

# 第161行：all_text → human_text
if re.search(pattern, human_text, re.IGNORECASE):  # 原: all_text
```

**#22-24 核心代码：**
```python
# llm.py
_deepseek_failed_until: float = 0.0

async def get_llm(...):
    if DEEPSEEK_API_KEY and time.monotonic() > _deepseek_failed_until:
        return ChatOpenAI(..., timeout=20)   # 新增 timeout=20
    if await _check_ollama():
        return ChatOllama(...)
    return ChatOpenAI(..., timeout=20)       # 最终兜底

async def invoke_with_timeout(llm, messages, timeout=25, purpose=""):
    try:
        return await asyncio.wait_for(llm.ainvoke(messages), timeout=timeout)
    except Exception as e:
        global _deepseek_failed_until
        if not isinstance(llm, ChatOllama):
            _deepseek_failed_until = time.monotonic() + 60.0
        raise

# agents/base.py ReAct 主循环（原第365行）
resp = await invoke_with_timeout(llm, messages, purpose=f"react_{intent}_r{i+1}")
# 超时时 break，走已有的 last_success 兜底
```

**#30 核心代码：**
```python
# agents/base.py
MAX_ITERATIONS_MAP = {"billing": 2, "food": 2, "faq": 1, "game": 2, "fault": 3}

# nodes/dispatcher.py — multi 路径
agent_results = await asyncio.wait_for(
    _run_agents_parallel(sub_tasks, context, history=history),
    timeout=4.0
)

# nodes/router.py — LLM 分类调用
resp = await asyncio.wait_for(llm.ainvoke([...]), timeout=1.5)
# 超时 fallback: intent="faq", confidence=0.3
```

---

### P2 — 下个 Sprint

| 决策 | 问题描述 | 文件 | 改动量 | 状态 |
|------|---------|------|--------|------|
| #21 | **Prompt Injection 防护**：`user_memory` 直接拼进 LLM context，攻击路径：恶意消息 → save_action → memory.get → 再入 prompt | `agents/base.py` | ~10行 | ❌ 未实施 |
| #26 | **guardrail 覆盖漏洞**：`post_process_pipeline` 两条 early return 路径绕过 `guardrail_check` | `post_process.py` + `guardrail.py` | ~5行 | ❌ 未实施 |
| #27-phase2 | **Checkpointer 切 AsyncPostgresSaver**，建 4张表（幂等），session_store 停写 | `graph.py` + `session_store.py` | ~20行 | ❌ 未实施（依赖 phase1） |
| #29 | **langmem feature flag**：`ENABLE_LANGMEM=false` 隔离，fire-and-forget，`learn_from_session` 正则保留 | `conversation_store.py` + `.env` | ~15行 | ❌ 未实施（依赖 #28） |
| #31 | **pgvector 暂缓**，用路径A（langmem 暴力 KNN，无需 pgvector 扩展），路径B触发条件：单用户记忆 >10K 或 KNN P99 >500ms | — | 0行（文档决策） | — |

---

## 二、已实施项（可跳过）

| 决策 | 内容 | 提交 |
|------|------|------|
| P0-B（#15） | dispatcher 画像裁剪注入（`_trim_user_memory` + `{**context}` 拷贝） | 已在代码 |
| greeting/complaint/clarify 意图 | dispatcher 零 LLM 快速返回 | 已在代码 |
| followup_order 意图 | 复用 food agent 查最近订单 | 已在代码 |
| negative_feedback 意图 | 直接回应不调 Agent | 已在代码 |
| billing FAQ 匿名放行 | `is_billing_faq` 判断，充值/价格类不要求 identified | 已在代码（`fd7c3bc`） |
| ReAct billing.* 参数保护 | base.py paper_id/client_id 强制覆盖（ReAct 层） | 已在代码（`38be003`） |
| fault anonymous 拦截 | dispatcher 对 anonymous 用户要求提供机器号 | 已在代码（`fd7c3bc`） |

---

## 三、明确搁置项

| 议题 | 搁置原因 | 重新评估条件 |
|------|---------|------------|
| P1-A Router 多意图分解前移 | multi 意图高频是未验证假设；qwen2.5:7b JSON 不稳定 | 采集 2 周 multi logging 数据后重评 |
| P2 云端总控同步层 | 单店 ROI 为负 | ≥3 家门店时再建 |
| pgvector 路径B（HNSW 索引） | 当前用户规模（单店数百用户）暴力 KNN 够用 | 单用户记忆 >10K 条或 KNN P99 >500ms |
| session_cache.py 双层缓存 | registry.py 已有缓存，升级现有比新建层成本低 | 已改为升级 registry（决策 #13） |
| L1 context 缓存 | conv_id 鸡蛋问题无解；`memory.get` 加入 IDEMPOTENT_TOOLS 替代 | memory.get 缓存不够用时再评估 |

---

## 四、Sprint 执行计划

### Sprint 1 — 止血 + 基础设施（第1-2周，~4.5d）

**前置（0.5d）**
- [ ] `db_pool.py` DB_NAME 统一为 `config.DB_NAME`（#33）
- [ ] `pip install langmem && pip check` 验证依赖兼容性

**并行组 A（1d，互不依赖）**
- [ ] `dispatcher.py` 加 `paper_id` alias（#18，1行）
- [ ] `base.py` fast_path lambda 修复 + ReAct billing 覆盖确认（#18，3行）
- [ ] `conversation_store.py` all_text → human_text（#25，2行）

**并行组 B（2d，互不依赖）**
- [ ] `llm.py` invoke_with_timeout + ChatOpenAI timeout=20 + circuit breaker（#22-23，10行）
- [ ] `agents/base.py` ReAct 主循环改用 invoke_with_timeout（#24，6行）
- [ ] `graph.py` / `main.py` InMemorySaver phase1（#27-phase1，~20行）

**收尾（0.5d）**
- [ ] `state.py` + `aggregator.py` SSE 断连修复（#19，9行）
- [ ] `_TRUSTED_PARAM_MAP` fault.report 越权修复（#20，3行）

---

### Sprint 2 — 持久化 + 调优（第3-4周，~5d）

**串行（3d，有依赖）**
- [ ] `graph.py` AsyncPostgresSaver phase2（#27-phase2，~20行）— 依赖 phase1 验证
- [ ] `graph.py` + `nodes/intake.py` Store namespace 实现（#28，~25行）— 依赖 phase2

**并行组 C（2d）**
- [ ] `agents/base.py` + `nodes/dispatcher.py` + `nodes/router.py` MAX_ITERATIONS + 超时（#30，~15行）
- [ ] `post_process.py` + `guardrail.py` early return guardrail 修复（#26，5行）
- [ ] `agents/base.py` + `nodes/router.py` fast_path 命中率 logging（#34，5行）

---

### Sprint 3 — 记忆智能化（第5-6周，~3d）

- [ ] `conversation_store.py` langmem gate 设计（#32，~10行）— 确认意图级跳过逻辑
- [ ] `.env` + `conversation_store.py` langmem ENABLE_LANGMEM=false（#29，~15行）
- [ ] langmem 端到端验证（语义召回 vs 正则，A/B 对比）

---

## 五、关键约束与注意事项

### 依赖链（不可乱序）
```
db_pool fix(#33) → Checkpointer phase1(#27) → phase2 → Store(#28) → langmem(#29)
paper_id fix(#18) → MAX_ITERATIONS 降级(#30)   ← 先修 fast_path，再调迭代上限才有意义
invoke_with_timeout(#22) → circuit breaker(#23) → fallback chain(#24)
```

### 已知的未解决矛盾
1. **fast_path billing 命中率无监控**：#18 修复后需补 logging 验证，否则同类 bug 会再次隐身
2. **30项决策中 ~22项是纯文档决策**（代码未改动），存在决策债累积，每 Sprint 开始前做 decision audit
3. **langmem 读取侧开销**：#32 必须先做意图级 gate，再启用语义召回，否则 70% 简单请求（fast_path）会白白多一次 embedding + KNN（约 +150ms）

### 生产环境 Checklist（Checkpointer 接入前）
- [ ] 确认生产 PG 版本 ≥ 14（AsyncPostgresSaver 要求）
- [ ] 确认 `card_id` 是店铺级唯一还是全局唯一（影响 Store namespace 设计）
- [ ] `db_pool.py` 连接池 max_size 从 10 升到 15（Store + Checkpointer 独立连接池）
- [ ] 如未来需要 pgvector（路径B）：Supabase 默认可用；阿里云 RDS 需提前走 DBA 审批（1-2周）

---

## 六、速查：每个文件涉及的决策

| 文件 | 涉及决策 | Sprint |
|------|---------|--------|
| `nodes/dispatcher.py` | #15(已做), #16, #18(P0), #30 | 1 |
| `agents/base.py` | #18(P0), #20, #21, #24, #30, #34 | 1-2 |
| `tools/registry.py` | #13, #14, #17 | 1（已设计，待实施） |
| `llm.py` | #22, #23 | 1 |
| `conversation_store.py` | #25(P1), #29, #32 | 1 / 3 |
| `state.py` | #16, #19 | 1 |
| `nodes/aggregator.py` | #4, #19 | 1 |
| `nodes/router.py` | #9, #10, #30, #34 | 1-2 |
| `graph.py` | #27, #28, #31 | 1-2 |
| `db_pool.py` | #33(P0前置) | 1（前置） |
| `post_process.py` | #26 | 2 |
| `guardrail.py` | #26 | 2 |
| `desktop-pet/src/chat/main.ts` | #7, #11 | 独立 |
