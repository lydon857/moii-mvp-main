# 8PClaw LangGraph 性能优化深度分析

> **基于 Claude Code 设计哲学 + 中间件实测数据**
> **日期**: 2026-04-01

---

## 一、当前性能基线（中间件实测）

```
[intake]     0.0s    ← 上下文解析 + 身份识别
[router]     0.0s    ← 关键词命中时零延迟
[dispatcher] 14.7s   ← 🔴 瓶颈：Agent ReAct 循环
[aggregator] 0.0s    ← 单 Agent 直接透传
```

**典型请求耗时分解（查余额，machine_id=PC017）：**

```
intake:
  ├─ 解析 [上下文: machine_id=PC017]     1ms
  ├─ queryClientUser (HTTP)              200-300ms × 2次重试
  ├─ user.init (HTTP)                    150-250ms
  └─ 小计                                350-800ms

router:
  └─ 关键词 "余额" 命中 billing           1ms

dispatcher → billing_agent:
  ├─ LLM 调用 #1 (思考+决定调工具)        1000-1200ms  ← Ollama qwen2.5:14b
  ├─ execute_tool("billing.balance")      200-300ms
  ├─ LLM 调用 #2 (生成最终回复)           1000-1200ms  ← Ollama qwen2.5:14b
  └─ 小计                                2200-2700ms

aggregator:
  └─ 单 Agent 直接用 answer               1ms

DB 持久化:
  ├─ save_session                         20-100ms
  └─ save_message × 2                    30-100ms

总计: ~3.5-4.5s（理论值）
实际: 14.7s（Ollama 推理慢于预期）
```

---

## 二、优化项详细分析

### 🔴 优化项 1：ReAct 循环 LLM 调用优化

#### 为什么优化

| | 优化前 | 优化后 |
|--|--------|--------|
| **每次请求 LLM 调用数** | 2-5 次（最坏 5 轮 ReAct） | 1-2 次 |
| **单次 LLM 延迟** | 1000-1200ms (14b) | 500-800ms (7b) |
| **JSON mode 开销** | 强制 JSON 格式，慢 10-15% | 可选，按需开启 |

#### 不优化的结果

- 每个请求浪费 2-3 次不必要的 LLM 调用
- 14b 模型在网吧简单场景（查余额、点可乐）严重过配
- MAX_ITERATIONS=5 对所有意图一视同仁，billing 查余额也可能跑 5 轮
- **用户体感延迟 15-25 秒**

#### 优化后的结果

```python
# 1. 模型降级: qwen2.5:14b → qwen2.5:7b（网吧场景足够）
# 收益: 单次 LLM -400ms，2 次调用 -800ms

# 2. MAX_ITERATIONS 按意图分化
INTENT_MAX_ITERATIONS = {
    "billing": 2,  # 查余额最多 2 轮
    "food": 2,     # 点餐最多 2 轮
    "fault": 4,    # 故障排查需要多轮
    "game": 3,     # 游戏推荐可能追问
    "faq": 2,      # FAQ 直接回答
}
# 收益: 平均减少 1-2 次无效 LLM 调用，-500-1000ms

# 3. 简单查询快速路径（跳过 ReAct，直接调工具）
# "查余额" → 不需要 LLM 思考，直接调 billing.balance
# 收益: 跳过 1 次 LLM 调用，-500-800ms
```

**预估收益: -1.5~2.5s（占总延迟 40-60%）**

---

### 🔴 优化项 2：Intake HTTP 调用并行化

#### 为什么优化

当前 intake 中 `user.info` 和 `user.init` 是**串行调用**：

```
当前（串行）:
  user.info(PC017)  ──200ms──→ 拿到 paper_id
                                    ↓
  user.init(paper_id) ──200ms──→ 拿到 user_memory
  总计: 400ms

优化后（并行+缓存）:
  同一会话第 2 轮起，session_store 已有 card_id:
  → 跳过 user.info + user.init
  总计: 0ms（命中缓存）
```

#### 不优化的结果

- 每次新会话首轮 400-800ms 花在身份识别
- 8圈接口偶发 400 时，重试导致 800-1600ms
- **多轮对话每轮都重新调 user.init**（P0-1 已修复，但首轮仍需优化）

#### 优化后的结果

```python
# 1. 首轮: user.info 结果缓存 30 秒
# 同一 PC 在 30s 内的后续请求直接命中缓存
# 收益: -200-300ms

# 2. session_store 已解决多轮重复调用
# 第 2 轮起完全跳过 intake HTTP
# 收益: -400-800ms（第 2 轮+）
```

**预估收益: -200~300ms（首轮），-400~800ms（后续轮）**

---

### 🔴 优化项 3：Router 关键词覆盖率

#### 为什么优化

| | 关键词命中 | LLM 分类 |
|--|-----------|---------|
| **延迟** | 1-2ms | 800-1200ms |
| **当前命中率** | ~75-80% | 20-25% 请求 |
| **成本** | 0 | 1 次 LLM 调用 |

#### 不优化的结果

- 20-25% 的请求多等 800-1200ms（LLM 路由分类）
- "套餐""显示屏黑了""网络延迟"等常见表达未覆盖
- 关键词匹配无长度排序，"吃鸡"可能被"吃"先命中 food

#### 优化后的结果

```python
# 1. 补充长尾关键词（+30 个）
"billing": [..., "套餐", "包时", "扣费", "余额不足", "欠费"]
"fault":   [..., "显示屏", "网络延迟", "掉线", "闪退", "蓝屏死机"]
"food":    [..., "外卖", "小食", "方便面", "矿泉水"]
"game":    [..., "联机", "单机", "网游", "手游", "电竞"]
# 收益: 命中率 75% → 90%，减少 15% 的 LLM 调用

# 2. 关键词长度排序（长优先）
keywords = sorted(keywords, key=len, reverse=True)
# "吃鸡" 在 "吃" 之前匹配，避免误判 food
# 收益: 准确率 +2-3%

# 3. ROUTER_CONFIDENCE_THRESHOLD 从 0.7 → 0.8
# LLM 低置信度时不强行分类，改为 faq 兜底
# 收益: 减少误分类导致的无效 Agent 调用
```

**预估收益: -120~200ms（均摊到所有请求）**

---

### 🟠 优化项 4：多意图分解规则化

#### 为什么优化

| | LLM 分解 | 规则分解 |
|--|---------|---------|
| **延迟** | 800-1000ms | 1-2ms |
| **触发频率** | 10% 请求 | 同上 |
| **准确率** | ~90% | ~85% |

#### 不优化的结果

- 每个多意图请求多花 800-1000ms 在 LLM 分解上
- "查余额再来杯可乐"这种简单模式也走 LLM

#### 优化后的结果

```python
# 规则分解（覆盖 85% 的多意图场景）:
# "查余额再来杯可乐" → 用"再"分割 → ["查余额", "来杯可乐"]
# "电脑蓝屏了顺便查下余额" → 用"顺便"分割
# 仅复杂场景（3+ 意图、嵌套表达）才走 LLM
```

**预估收益: -600~800ms（10% 流量）**

---

### 🟠 优化项 5：异步持久化

#### 为什么优化

```
当前（阻塞）:
  LangGraph 执行完成
    → save_session (20-100ms)  ← 用户等待
    → save_message (30-100ms)  ← 用户等待
    → 返回响应
  总计: +50-200ms

优化后（异步）:
  LangGraph 执行完成
    → 返回响应  ← 立即返回
    → asyncio.create_task(save_session)  ← 后台
    → asyncio.create_task(save_message)  ← 后台
  总计: +0ms
```

#### 不优化的结果

- 每个请求多等 50-200ms（DB 写入）
- 用户无法感知到写入过程，纯浪费

#### 优化后的结果

- 主路径零 DB 写入延迟
- 异常情况下丢失 1 条消息记录（可接受）

**预估收益: -50~200ms（100% 请求）**

---

### 🟠 优化项 6：工具结果缓存

#### 为什么优化

```
场景: 用户连续问
  "我还有多少钱"     → billing.balance(paper_id)  200ms
  "消费记录呢"       → billing.consume(paper_id)  200ms
  "够不够买套餐"     → billing.balance(paper_id)  200ms  ← 重复调用
  "有什么套餐"       → billing.package(paper_id)  200ms
                     + billing.balance(paper_id)  200ms  ← 又重复
```

#### 不优化的结果

- 10 秒内同一用户的相同查询重复调用上游 API
- billing.balance 在一次对话中可能被调 3-5 次（agent 每次推理都查）

#### 优化后的结果

```python
# 幂等工具结果缓存 TTL=10s
IDEMPOTENT_TOOLS = {"billing.balance", "billing.package", "user.info"}

# 首次: billing.balance → HTTP 200ms → 缓存
# 10 秒内: billing.balance → 命中缓存 → 0ms
```

**预估收益: -100~400ms（多轮对话场景）**

---

### 🟡 优化项 7：简单查询快速路径

#### 为什么优化

当前所有请求都走完整 ReAct 循环：

```
"查余额" → LLM思考(800ms) → "我需要调 billing.balance" → 调工具(200ms) → LLM总结(800ms)
```

但"查余额"这种明确意图不需要 LLM 思考：

```
"查余额" → 关键词命中 billing → card_id 已知 → 直接调 billing.balance → 格式化结果
```

#### 不优化的结果

- 最简单的查询也要 2 次 LLM 调用（1600-2400ms）
- 简单场景和复杂场景共享同一个慢路径

#### 优化后的结果

```python
# 快速路径规则:
FAST_PATH = {
    "billing.查余额": {"tool": "billing.balance", "args_from": ["paper_id"]},
    "billing.查消费": {"tool": "billing.consume", "args_from": ["paper_id"]},
    "billing.查套餐": {"tool": "billing.package", "args_from": ["paper_id"]},
    "food.查菜单":    {"tool": "food.menu", "args_from": []},
    "food.查热销":    {"tool": "food.hot", "args_from": []},
}
# 条件: 关键词命中 + 参数齐全 → 跳过 ReAct，直接调工具 + 格式化
# 参数不全 → 走正常 ReAct（LLM 追问）
```

**预估收益: -1000~2000ms（40-50% 的请求可走快速路径）**

---

## 三、优化路线图

```mermaid
gantt
    title 优化实施计划
    dateFormat YYYY-MM-DD
    section P0 立即优化
        模型降级 7b              :p0a, 2026-04-01, 1d
        关键词覆盖率提升          :p0b, 2026-04-01, 1d
        Intake 缓存              :p0c, 2026-04-01, 1d
    section P1 短期优化
        异步持久化               :p1a, after p0c, 1d
        多意图规则分解            :p1b, after p0c, 2d
        MAX_ITERATIONS 分化      :p1c, after p0c, 1d
    section P2 中期优化
        工具结果缓存              :p2a, after p1b, 2d
        简单查询快速路径          :p2b, after p1b, 3d
        Router 置信度优化         :p2c, after p1b, 1d
```

## 四、预期效果汇总

### 单意图请求（90% 流量，如"查余额"）

| 阶段 | 当前 | 优化后 | 节省 |
|------|------|--------|------|
| intake | 350-800ms | 0-300ms | 50-500ms |
| router | 1ms | 1ms | 0 |
| agent ReAct | 2200-2700ms | 500-1000ms | 1200-1700ms |
| aggregator | 1ms | 1ms | 0 |
| DB 持久化 | 50-200ms | 0ms (异步) | 50-200ms |
| **总计** | **~3.5-4.5s** | **~0.5-1.3s** | **~2.5-3.5s** |

### 多意图请求（10% 流量，如"查余额+推游戏"）

| 阶段 | 当前 | 优化后 | 节省 |
|------|------|--------|------|
| intake | 350-800ms | 0-300ms | 50-500ms |
| router | 1ms | 1ms | 0 |
| 意图分解 | 800-1000ms | 1-2ms (规则) | 800-1000ms |
| agents (并行) | 2200-2700ms | 500-1000ms | 1200-1700ms |
| aggregator (融合) | 800-1000ms | 500-800ms | 200-300ms |
| **总计** | **~4.5-5.5s** | **~1.0-2.1s** | **~3.0-4.0s** |

### 关键指标对比

| 指标 | 当前 | 目标 | 提升 |
|------|------|------|------|
| 平均响应时间 | 14-25s | 1-3s | **80-90%** |
| 首 token 延迟 | 14-25s | 0.5-1.5s | **90%+** |
| LLM 调用次数/请求 | 2-5 次 | 1-2 次 | **50-60%** |
| 关键词路由命中率 | 75% | 90%+ | **+15%** |
| 8 圈 API 重复调用 | 3-5 次/会话 | 1-2 次 | **60%** |

> **注：当前实测 14.7s 的 dispatcher 延迟，主要瓶颈是 Ollama qwen2.5:14b 在 Apple M4 上的推理速度。
> 切换到 7b 模型或优化 ReAct 循环后，预期降至 1-3s。**

---

## 五、不优化的风险

| 风险 | 影响 | 概率 |
|------|------|------|
| 用户等待 15-25 秒放弃使用 | 产品体验差，用户流失 | 高 |
| 多轮对话上下文丢失 | 用户反复提供信息，体验恶劣 | ~~已修复~~ |
| LLM 成本线性增长 | 每请求 2-5 次调用，成本不可控 | 中 |
| 上游 API 抖动级联放大 | 无缓存 + 无熔断，重试雪崩 | 中 |
| 路由误分类 | 用户问题被错误 Agent 处理，答非所问 | 低（但影响信任） |
| DB 表膨胀 | langgraph_sessions + conversation_messages 无清理 | 长期 |
