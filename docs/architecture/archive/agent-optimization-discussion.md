# LangGraph Agent 深度优化 — 多 Agent 方案讨论记录

> 参与角色：**架构师**（捍卫方案）/ **怀疑者**（挑战可行性）/ **实施者**（落地约束）
> 更新时间：2026-04-02

---

## 背景

在完成 A-D 四项基础优化（多轮上下文注入、降级链、新意图扩展、记忆反馈）后，对以下更深层优化方向进行三方评审。

---

## 第一轮：方案可行性评审

### 规划方案清单

| 编号 | 方案 | 优先级 |
|------|------|--------|
| P0-A | 工具结果差异化 TTL 缓存 | P0 |
| P0-B | 画像按意图裁剪注入 | P0 |
| P1-A | Router 多意图分解前移 | P1 |
| P1-B | post_process 瞬态意图短路 | P1 |
| L1 | 进程内 SessionContext 快速层 | P1 |
| P2 | 云端总控同步层 | P2 |
| Desktop | Desktop-pet 端侧 localStorage 缓存 | P2 |

### 三方讨论结果

**P0-A 工具缓存**
- 架构师：差异化 TTL（balance 30s / package 300s / food.hot 120s / fault 不缓存）+ 反向索引支持通配淘汰 + food.order 成功后淘汰 food.hot
- 怀疑者：当前无 `billing.recharge` 工具，invalidation 路径不存在，30s 兜底有数据错误风险
- **结论：做，但必须先补 `_CACHE_INVALIDATE_ON_SUCCESS` 钩子，哪怕是 no-op**

**P0-B 画像裁剪**
- 只改 `dispatcher.py`，state 不变，按 intent 过滤 user_memory 字符串片段
- multi 意图下每个子任务单独裁剪，`_run_agents_parallel` 接受 `full_memory` 参数
- **结论：直接做，零风险**

**P1-A Router 多意图分解前移**
- 节省 dispatcher 的第二次串行 LLM 调用（200-500ms）
- 风险：qwen2.5:7b 输出嵌套 JSON 不稳定；multi 意图召回率未知
- 架构师承认：**multi 意图高频是未验证假设**
- **结论：暂缓，先上 logging 采集 2 周真实 multi 数据**

**P1-B post_process 短路**
- `greeting / complaint / negative_feedback` 跳过 post_process_pipeline，只走 `sanitize_core_answer`
- **结论：做，但 `security_denial` 单独讨论（见第二轮）**

**L1 SessionContext**
- cachetools.TTLCache，key = conversation_id，TTL = SESSION_TTL_HOURS
- 存：balance / orders_this_session / intent_chain / user_memory_snapshot
- **结论：做，key 设计有争议（见第二轮）**

**P2 云端同步**
- 怀疑者：单店 ROI 负数，直接放弃
- 实施者：预埋 `pending_sync` 字段 0.5 天，主体暂缓
- **结论：主体放弃，只预埋字段 + TODO 注释**

**Desktop-pet localStorage**
- 怀疑者：多用户共机，localStorage 存的 user_name 会被不同用户共享，隐私泄露
- **结论：做，key 必须含 card_id 级别隔离**

---

## 第二轮：深化争议点

### 争议1：L1 key 设计 → 分层方案

**问题**：`billing.balance` 缓存生命周期与对话窗口无关，绑定 conv_id 导致关窗后重新查 API

**架构师读代码后结论**：分层是对的，两层生命周期根本不同

```
L1-context  key = conversation_id        TTL = session 级
            存：intent_chain / orders_this_session / user_memory_snapshot

L1-tool     key = (card_id, tool_name)   TTL = 工具独立（balance 60s）
            存：billing.balance / user.info 等跨窗口可复用结果
```

**裁定：采用两层 key，额外 +0.5 天工作量**

---

### 争议2：billing 前台充值信息断层

**问题**：用户在前台充值（不经过 AI），余额缓存永远不知道，代码无法解决

**架构师方案**：接受信息不对称，把主动权还给用户
- `billing.balance` 响应附带 `charged_at` 时间戳
- 回复中提示："余额为上次查询结果，如刚充值请说**刷新余额**"
- 用户说"刷新余额"时，强制 bypass L1-tool 缓存

**占位钩子保留**，注释写明"不解决前台充值场景"，防止未来维护者误判

**裁定：用户主动触发 cache-bust，不假装缓存总是正确的**

---

### 争议3：intake_node 的 L1 miss 坑

**问题**：同一 conv_id 续聊，L1 TTL 过期 → intake_node 误判为首轮 → 新建 session_id → 与 session_store PG 里已有的冲突

**注意**：本项目 session_store 是**手写自定义持久层**（非 LangGraph 原生 checkpointer），key = conversation_id，跨进程重启数据保留在 PG

**裁定：坑成立，intake_node 需加 fallback 分支**
```python
# intake_node L1 miss 时的正确逻辑
if not l1_context:
    existing = await load_session(conv_id)   # 先查 session_store
    if existing and existing.get("session_id"):
        session_id = existing["session_id"]  # 恢复，不新建
    else:
        # 真正的首轮，调 user.init 新建
        ...
```

---

### 争议4：security_denial 是否应移出短路集合

**怀疑者**：guardrail 异常路径下 intent 未被正确设置 → LLM 内容被短路带走 → 无日志无二次 guardrail_check，静默漏洞

**裁定：security_denial 移出 `_CANNED_INTENTS`，始终走完整 pipeline**

```python
# aggregator.py
_CANNED_INTENTS = frozenset({
    "greeting",
    "complaint",
    "negative_feedback",
    # security_denial 移出：必须经过 guardrail_check 二次校验
})
```

---

## 两轮讨论形成的工程决策（可执行清单）

| # | 决策 | 涉及文件 |
|---|------|---------|
| 1 | L1 分两层 key（context=conv_id / tool=(card_id,tool_name)） | `session_cache.py`（新建） |
| 2 | billing.balance 响应加 `charged_at`，回复提示"刷新余额"触发 cache-bust | `agents/billing.py` |
| 3 | intake_node L1 miss → 先查 session_store → 有则恢复 session_id | `nodes/intake.py` |
| 4 | security_denial 移出 `_CANNED_INTENTS` | `nodes/aggregator.py` |
| 5 | P1-A 上线前加 multi 意图 logging，采够数据再决定 | `nodes/router.py` |
| 6 | `pending_sync` 字段预埋，主体不建 | `api-server/apps/memory/main.py` |
| 7 | Desktop-pet localStorage key 含 card_id，换用户时 removeItem | `desktop-pet/src/chat/main.ts` |

---

## 第三轮讨论

> 议题：A-E 五项实现细节落地设计
> 参与角色：架构师 / 怀疑者 / 实施者

### 议题 A：session_cache.py 数据结构与接口

**架构师方案**：新建 `session_cache.py`，模块级单例 `SessionCache`，内部包装两个 `TTLCache` 实例（分离两层生命周期）：
- `_ctx`：key = `conv_id`，TTL = 900s（对话活跃窗口）
- `_tool`：key = `(card_id, tool_name)`，TTL 按工具分级（balance 30s / package 300s / fault 120s）
- 对外暴露：`get_ctx / set_ctx / get_tool / set_tool / bust_tool / invalidate_all_tools`
- 定时 GC：`main.py` startup 挂 `asyncio.create_task` 每 5min 调 `gc()`

**怀疑者挑战**：
- `cachetools.TTLCache` 非线程安全，asyncio 并发写存在 TOCTOU（尤其 L1 miss → populate 路径）
- `(card_id, tool_name)` 跨 agent 共享缓存：不同 agent 用相同 card_id 调同名工具结果会被复用，参数差异可能导致语义错误

**裁定：做，两个修正**
1. 加 `threading.Lock`（GIL 下够用），wrap 所有读写操作
2. `(card_id, tool_name)` 跨 agent 共享缓存 **可接受**——同一 card_id 的 `billing.balance` 无论哪个 agent 查结果语义相同；如果未来出现参数差异化的工具，key 升级为 `(card_id, tool_name, hash(params))` 再处理
3. `cachetools` 已在 `requirements.txt`，无新增依赖

```python
# session_cache.py 核心接口
class SessionCache:
    def __init__(self, ctx_ttl=900, tool_ttl=60):
        self._ctx   = TTLCache(maxsize=512,  ttl=ctx_ttl)
        self._tool  = TTLCache(maxsize=2048, ttl=tool_ttl)
        self._lock  = threading.Lock()

    def get_ctx(self, conv_id: str) -> dict | None: ...
    def set_ctx(self, conv_id: str, val: dict) -> None: ...
    def get_tool(self, card_id: str, tool_name: str) -> dict | None: ...
    def set_tool(self, card_id: str, tool_name: str, val: dict, ttl=None) -> None: ...
    def bust_tool(self, card_id: str, tool_name: str) -> None: ...

_TOOL_TTL = {"billing.balance": 30, "billing.package": 300, "fault.list": 120}

_cache: SessionCache | None = None
def get_session_cache() -> SessionCache: ...
```

---

### 议题 B：P1-A multi 意图 logging 字段设计

**架构师方案**：在 `router_node` 的 `return` 前统一打一条 `logger.info`，不引入独立 metrics sink，字段含：
`event / intent / confidence / route_stage / elapsed_ms / msg_len / kw_matched_intents / has_connector / has_correction / llm_raw_intent / is_multi_kw_hit`

**怀疑者挑战**：
- `logger.info` 默认走同步 `FileHandler`，容器/NFS 环境可能引入 5-50ms 抖动，污染 router latency 基线数据
- 如果日志字段含用户原始 utterance，是合规风险点（未脱敏）

**裁定：做，三个约束**
1. 不在日志中记录用户原始消息，只记录 `msg_len`（长度）和 `kw_matched_intents`（已命中的意图列表）
2. 只在 `intent == "multi"` 时打这条 log（不是每轮都打），降低 I/O 频率
3. `route_stage` 字段标记命中路径（`"kw_multi" | "llm_multi" | "connector_fallback_llm"`），是后期决策的核心维度

```python
# router_node 里，set_intent 之后
if result.get("intent") == "multi":
    logger.info(
        "multi_intent_sample intent=multi route=%s kw_hits=%s connector=%s confidence=%.2f msg_len=%d",
        _route_stage,
        ",".join(matched_intents) or "llm",
        has_connector,
        result.get("confidence", 0.0),
        len(q),
    )
```

---

### 议题 C："刷新余额" cache-bust 识别

**架构师方案**：加 `_cache_bust_kw` 列表到 router 的 security 检测区域之后，命中后 return `{"intent": "billing", "confidence": 1.0, "bust_cache": True}`，不新建 intent；`state.py` 加 `bust_cache: bool` 字段；billing agent 检测到后调 `bust_tool`

**怀疑者挑战**：
- "再查一次"太泛，用户说"再查一次故障记录"也会误触发 billing cache-bust
- "刚充值余额刷新了"是用户陈述事实（充值成功通知），不是请求刷新，会触发多余 API 调用

**裁定：做，收窄关键词**
1. 去掉"再查一次"，改为"再查一次余额"（带领域词约束）
2. "刚充值"等陈述性词汇可接受误触（最多多一次 API 调用，不产生错误数据，可接受）
3. `bust_cache` 字段在 aggregator 返回时清零，不污染下一轮

```python
# router.py — security_deny_kw 之后插入
_CACHE_BUST_KW = ["刷新余额", "再查一次余额", "最新余额", "实时余额", "刚充完", "充好了", "充值完成"]
if any(kw in q for kw in _CACHE_BUST_KW):
    return {"intent": "billing", "confidence": 1.0, "bust_cache": True}
```

---

### 议题 D：Desktop-pet localStorage key 格式与清除时机

**架构师方案**：key 格式 `pclaw_pet:{card_id}:{field}`，字段含 `conv_id / last_intent / session_ts / chat_history`；关窗清 `conv_id`/`last_intent`，保留 `chat_history`；换卡时清旧 card 全部 key；24h session_ts 兜底；匿名模式用 `pclaw_pet:anon:{machine_id}:{field}`

**怀疑者挑战**：
- 未登录聊天 → 登录后 card_id 出现，历史 key 不迁移，历史记录丢失
- 直接关窗不退出，下一个用户有概率看到上一个人的 chat_history

**裁定：接受现有设计，补充两个说明**
1. 匿名 → 登录的历史迁移：**本期不做**，anon key 的 chat_history 在登录时可读取并迁移到 card_id key（预留 `migrateChatHistory(anonKey, cardKey)` 接口，不实现主体）
2. 关窗不退出留下 chat_history：**是期望行为**（网吧用户暂离），隐私风险由 card_id 隔离兜底（不同卡不同 key），同卡同用户复用是正确的；有明确的 card_id 是否含 PII 需确认：如果是系统内部的 paper_id（非真实手机号/身份证号衍生）则直接用；若含 PII 改为 `pclaw_pet:{sha256(card_id)[:12]}:{field}`

```typescript
// 精确 key 格式（card_id = 系统内部 paper_id，非 PII）
const NS = "pclaw_pet";
const key = (cardId: string, field: string) => `${NS}:${cardId}:${field}`;

// 关窗：清状态，保历史
onClose(cardId) → removeItem(conv_id), removeItem(last_intent)

// 换卡：清旧卡全部 key
onUserSwitch(oldCard, newCard) → clearAllForCard(oldCard)

// 24h 兜底（窗口打开时检查）
if (Date.now() - sessionTs > 86400_000) { removeItem(conv_id); removeItem(last_intent); }
```

---

### 议题 E：`_trim_user_memory` 边界情况

**架构师方案**：按意图关键词过滤 `##` 分段，空结果兜底返回完整 memory，多层降级链处理 None/控制字符/无意义占位符/意外 JSON/超长截断

**怀疑者挑战**：
- 静默降级返回空字符串与"画像本来就空"无法区分，排查困难
- 截断发生在 JSON 结构中间（格式迭代时），LLM 会尝试理解残缺数据，比空字符串更危险

**裁定：做，三个修正**
1. `faq / greeting / clarify` 意图直接返回空串（不需要画像，节省 token）
2. `multi` 和未知意图返回完整 memory（不过滤，避免丢失相关段落）
3. 截断必须在句子边界（`。/ \n / ；`），不能硬截；意外 JSON 如果无法提取 summary 字段则返回空串而非截断 JSON

```python
_INTENT_KW = {
    "billing":  ["余额", "充值", "消费", "套餐", "账单"],
    "food":     ["点餐", "吃", "喝", "菜单"],
    "fault":    ["故障", "蓝屏", "卡顿", "报障"],
    "game":     ["游戏", "推荐", "开黑"],
    "faq":      None,   # None = 返回完整 memory（faq 单独处理）
}
_NO_MEMORY_INTENTS = {"faq", "greeting", "clarify"}

def _trim_user_memory(user_memory: str, intent: str) -> str:
    if not user_memory or intent in _NO_MEMORY_INTENTS:
        return ""
    if intent in ("multi", "") or intent not in _INTENT_KW:
        return user_memory   # 未知意图，不裁剪
    keywords = _INTENT_KW.get(intent)
    if keywords is None:
        return user_memory
    segments = [s.strip() for s in user_memory.split("##") if s.strip()]
    if not segments:
        return user_memory
    matched = [s for s in segments if any(kw in s for kw in keywords)]
    return ("## " + "\n## ".join(matched)) if matched else user_memory
```

---

## 第三轮工程决策（追加到执行清单）

| # | 决策 | 涉及文件 |
|---|------|---------|
| 8 | `session_cache.py` 两层 TTLCache + threading.Lock，模块单例 | `session_cache.py`（新建） |
| 9 | multi logging 只打 multi 路径，不含原始 utterance，含 `route_stage` / `kw_matched_intents` | `nodes/router.py` |
| 10 | `bust_cache` 关键词 → router 返回 `bust_cache=True` → billing agent 调 `bust_tool`，不新建 intent | `nodes/router.py` / `state.py` / `agents/billing.py` |
| 11 | localStorage key 格式 `pclaw_pet:{card_id}:{field}`，关窗清状态保历史，换卡清旧卡全部 key | `desktop-pet/src/chat/main.ts` |
| 12 | `_trim_user_memory(memory, intent)` 接受 intent 参数，faq/greeting 返空，multi 返完整 | `utils.py` 或 `intake.py` 内联 |

---

## 第四轮讨论

> 议题：F-J 五项实现细节深化（缓存架构、context 注入、bust 传递、失效钩子）
> 触发背景：读代码发现 `tools/registry.py` 已有 TTL=10s 的简单工具缓存，与 Round 3 设计的 L1-tool 层存在重叠

### 议题 F：registry.py 现有缓存 vs L1-tool 层的协调

**架构师方案**：两套缓存叠加，L1-tool（30-300s）在外、registry request 缓存（10s）在内。

**怀疑者挑战**：bust 操作只清 L1，但 10s request 缓存仍存活，用户说"刷新余额"后在 10s 窗口内所有调用都被旧缓存拦截，bust 形同虚设。

**实施者评估**：直接升级现有 registry 缓存成本最低——把 `CACHE_TTL = 10` 改成按工具名的 TTL dict，加 `force_refresh` 参数，8 行搞定，不新建文件。

**裁定：放弃双层缓存，直接升级 registry 现有缓存**
1. `CACHE_TTL` 改为 dict，差异化 TTL（balance/consume 15s、package 60s、food.menu 120s、food.hot 30s）
2. `execute_tool(tool_name, args, force_refresh=False)` 加参数，`force_refresh=True` 时跳过缓存
3. bust_cache 信号传到 billing agent 时，调 `execute_tool(..., force_refresh=True)` 即可，双层联动失效问题消解

```python
# registry.py — CACHE_TTL 改为 dict
CACHE_TTL: dict[str, int] = {
    "billing.balance": 15, "billing.consume": 15,
    "billing.package": 60, "user.info": 30,
    "food.menu": 120,      "food.hot": 30,
}

async def execute_tool(tool_name: str, args: dict, force_refresh: bool = False) -> dict:
    ...
    if tool_name in IDEMPOTENT_TOOLS and not force_refresh:
        cached = _get_cached(cache_hit_key)
        ...
    _set_cache(cache_hit_key, ret, tool_name)   # 传入 tool_name 取对应 TTL
```

---

### 议题 G：intake_node 加 L1 context 缓存

**架构师方案**：新建 `_L1_CTX` dict，key=machine_id，缓存 user.info 结果。

**怀疑者挑战**：`conv_id` / `thread_id` / `session_id` 三个 ID 层次不同，首轮 session_id 为空，鸡蛋问题无解。

**实施者评估**：读代码后发现 intake 的外部 HTTP 调用天然只在状态变化时触发（首轮才调 user.info），真正有重复调用风险的是 `memory.get`（`not state.get("user_memory")` 可能每轮触发）。

**裁定：不建 L1 context 缓存层，把 `memory.get` 加入 IDEMPOTENT_TOOLS**
- `memory.get` 加入 `IDEMPOTENT_TOOLS`，TTL=60s，key 含 card_id（args 里已有），天然隔离
- conv_id 问题整个消解，不用修改 state.py 和 dify_compat.py
- 工作量：F 中 CACHE_TTL dict 追加一行即可，**零额外代码**

---

### 议题 H：dispatcher 画像裁剪注入点（P0-B 落地）

**怀疑者挑战**：多意图并行子任务共享同一 context dict 引用，直接修改会竞态污染。

**裁定：做，用 `{**context}` 拷贝隔离，约 23 行**

```python
# dispatcher.py 单意图路径（第147行前）
trimmed = _trim_user_memory(state.get("user_memory", ""), intent)
result = await agent_fn(last_msg, {**context, "user_memory": trimmed}, history=history)

# _run_one 内部（多意图，**必须拷贝**）
async def _run_one(task: dict) -> dict:
    intent = task["intent"]
    sub_context = {**context, "user_memory": _trim_user_memory(context["user_memory"], intent)}
    result = await (get_agent(intent) or get_agent("faq"))(task["sub_query"], sub_context, history=history)
    return {"intent": intent, "sub_query": task["sub_query"], "result": result}
```

`_trim_user_memory` 放在 `dispatcher.py` 顶部，`faq/greeting/clarify` 返回空串，`multi/未知` 返回完整 memory，其他按关键词过滤句子。`{**context}` 拷贝是必须的，不能省。

---

### 议题 I：bust_cache 字段传递路径

**怀疑者挑战**：`AgentState` 未定义 `bust_cache`，LangGraph state merge 时会静默丢弃。billing agent 拿到的是 `context` dict，不是 state。

**裁定：state.py 加字段，走 context 路径，约 7 行涉及 4 文件**

传递链：`router` → `state.bust_cache` → `dispatcher` 读取后注入 `context["_bypass_cache"]` → `billing agent` 调 `execute_tool(..., force_refresh=True)`

```python
# state.py — AgentState 加字段（LangGraph total=False，不强制写入）
bust_cache: bool

# router.py — bust_cache_kw 命中时
return {"intent": "billing", "confidence": 1.0, "bust_cache": True}

# dispatcher.py — context 构建后
if state.get("bust_cache"):
    context["_bypass_cache"] = True

# agents/billing.py 或 base.py — execute_tool 调用处
force_refresh = ctx.get("_bypass_cache", False)
result = await execute_tool(tool_name, call_args, force_refresh=force_refresh)
```

aggregator 返回时加 `"bust_cache": False` 清零。router 每轮覆盖写，不存在跨轮残留问题。

---

### 议题 J：_CACHE_INVALIDATE_ON_SUCCESS 钩子（P0-A 前置）

**怀疑者挑战**：`_tool_cache` 的 key 是 MD5 hash，无法做 tool_name 前缀匹配，全局失效会让所有用户的 food.hot 缓存同时失效，高峰期造成雪崩。

**裁定：本轮不做主体，只预埋空 dict + TODO**
- food.hot 的 TTL 在议题 F 中已设为 30s，自然过期足够
- 如果要精确失效需要辅助 index（`_tool_name_index: dict[str, list[str]]`），实现成本 20 行，ROI 低
- 预埋：

```python
# registry.py — 新增，主体暂缓
_INVALIDATE_ON_SUCCESS: dict[str, list[str]] = {
    # TODO: food.order 成功后失效 food.hot（需先解决 hash key 无法前缀匹配的问题）
    # TODO: billing.recharge 成功后失效 billing.balance（工具尚未实现）
}
```

---

## 第四轮工程决策（追加到执行清单）

| # | 决策 | 涉及文件 |
|---|------|---------|
| 13 | `CACHE_TTL` 改为 dict（差异化 TTL）+ `execute_tool` 加 `force_refresh` 参数 | `tools/registry.py` |
| 14 | `memory.get` 加入 `IDEMPOTENT_TOOLS`（TTL 60s），取消 L1 context 缓存层计划 | `tools/registry.py` |
| 15 | dispatcher 单意图/多意图路径均用 `{**context, "user_memory": trimmed}` 拷贝传入 | `nodes/dispatcher.py` |
| 16 | bust_cache 链路：state 字段 → context `_bypass_cache` → `force_refresh=True` → aggregator 清零 | `state.py` / `nodes/router.py` / `nodes/dispatcher.py` / `agents/billing.py` / `nodes/aggregator.py` |
| 17 | `_INVALIDATE_ON_SUCCESS` 空 dict 预埋，主体不建（food.hot TTL 30s 足够） | `tools/registry.py` |

---

## 第五轮讨论

> 议题：K-O 读代码后发现的新问题（1 个假设不成立 + 2 个 bug + 2 个安全漏洞）

### 议题 K：post_process_pipeline 对 user_memory 的重复注入

**提出背景**：aggregator 传给 post_process 的是完整 user_memory（state 级别），担心 billing 意图下食物偏好也进了推荐引擎。

**代码事实**：`reply_enhancer._parse_profile()` 提取的字段（games/drinks/foods）进入各场景函数时已按意图分路：`_enhance_billing()` 只读 games，`_enhance_food()` 只读 drinks，且 post_process.py 按 intent 路由调用——不存在跨场景污染。

**裁定：K 不成立，0 行改动**。user_memory 在 enhancer 层已被结构化解析，原样拼进 LLM 的是 base.py 第331-334行（context 注入），那是 O 议题范畴。

---

### 议题 L：fast_path billing 永不命中（P0 Bug）

**代码事实**：`FAST_PATH_RULES`（base.py 第75-77行）billing 规则的 `required_ctx = ["paper_id"]`，但 dispatcher 构建 context 时 key 是 `"card_id"`（第57行）。`ctx.get("paper_id")` 永远 None → `all(...)` 永远 False → billing fast_path 从未命中，每次查余额都多走 1-2 轮 ReAct（+200-500ms）。

同样问题出现在 base.py 第408行的 ReAct 安全覆盖逻辑（`context.get("paper_id")` 也永远空，billing 工具的参数未被可信 context 覆盖）。

**怀疑者确认**：`lambda ctx, msg: {"paper_id": ctx["paper_id"]}` 是死代码，永远不执行，所以 KeyError 不会发生，但 fast_path 也永远不生效。

**裁定：P0 立即修，约 4 行**

```python
# dispatcher.py — context 字典加 paper_id alias（1行）
"paper_id": state.get("card_id", ""),   # fast_path 需要

# base.py — FAST_PATH_RULES billing 3条规则 required_ctx 不变，只改 lambda（3行）
lambda ctx, msg: {"paper_id": ctx.get("card_id") or ctx.get("paper_id", "")}

# base.py 第408行 — ReAct 安全覆盖修复（2行，合并入同 PR）
trusted = context.get("card_id") or context.get("paper_id", "")
if trusted: args["paper_id"] = trusted
```

---

### 议题 M：session_store 保存时序（SSE 断连丢数据）

**代码事实**：streaming 模式下 `save_session` 在 `handle_chat_streaming` 生成器末尾（dify_compat.py 第193-198行）。客户端断开 SSE 连接时，ASGI 框架停止消费生成器，`save_session` 不执行。结果：billing 扣费已发生但 `last_intent` 未更新，下轮 state 读回旧值。

**怀疑者补充**：aggregator 拿不到 conv_id（`AgentState` 和 `_build_initial_state` 均未传入 `conversation_id` 字段）。

**裁定：P1 修复，约 9 行，分两步**

1. `state.py` 加 `conversation_id: str` 字段，`dify_compat._build_initial_state` 注入（3行）
2. `aggregator_node` 末尾用 `asyncio.create_task` 提前持久化，不依赖 SSE 流完成（6行）

```python
# aggregator.py 末尾 return 前
conv_id = state.get("conversation_id", "")
if conv_id:
    import asyncio
    from session_store import save_session as _save
    asyncio.create_task(_save(conv_id, {**state, "last_intent": next_last_intent}))
```

dify_compat 里的 `save_session` 保留作兜底（upsert 幂等，二次写无害）。

---

### 议题 N：fault.report machine_id 越权漏洞

**代码事实**：base.py 第406-411行只保护 `billing.*` 工具（覆盖 paper_id/client_id），`fault.*` 工具未覆盖 machine_id。用户在 PC001 发送"PC002 蓝屏了"，LLM 提取 machine_id=PC002 传给 fault.report，可越权报他人机器故障甚至触发 fault.restart（如果存在）。

fast_path 的 fault 规则已正确用 `ctx["machine_id"]`，漏洞只在 ReAct 路径。

**业务决策**：强覆盖（只能报自己机器），和 billing 同策略。

**裁定：P1 立即修，3 行**

```python
# base.py — 工具执行前，在 billing 保护块之后追加
if context and tool_name.startswith("fault."):
    if "machine_id" in args and context.get("machine_id"):
        args["machine_id"] = context["machine_id"]
```

更好的做法：把 billing 和 fault 的覆盖逻辑统一为 `_TRUSTED_PARAM_MAP` dict，未来新增工具只加一行 mapping：

```python
_TRUSTED_PARAM_MAP = {
    "billing.": {"paper_id": "card_id", "client_id": "machine_id"},
    "fault.":   {"machine_id": "machine_id"},
    "user.":    {"user_id": "user_id"},
}
```

---

### 议题 O：user_memory 进入 ReAct prompt 的注入风险

**代码事实**：`base.py` 第331-334行把整个 context dict（含 user_memory）直接拼进 `[上下文信息]` 消息传给 LLM。`aggregator.py` 第128行把用户原始消息（`last_msg`）写入 `memory.save_action` 的 `text_content`，下次 `memory.get` 读回后进入 user_memory → 再次进 prompt，形成闭环。

**攻击路径**：用户发送包含 prompt injection 内容的消息 → save_action 存入 → memory.get 读回 → 拼进 LLM 上下文 → 影响 LLM 行为。实际风险大小取决于 memory API 是否对 text_content 做结构化摘要（结构化则难注入，原文拼接则高风险）。

**裁定：P2，两层防护，约 10 行**

**第一层：base.py 加 `_sanitize_memory`，user_memory 物理分离**

```python
# base.py 第330行前，新增
_INJECTION_RE = re.compile(
    r'(?i)(忽略|忘记|你现在是|system\s*:|<\s*/?system\s*>|ignore\s+instructions?)'
)
def _sanitize_memory(text: str) -> str:
    return _INJECTION_RE.sub('', text)[:500]

# 第331-334行改为：
SAFE_CTX_KEYS = {"card_id", "machine_id", "user_id", "site_id", "paper_id"}
ctx_items = {k: v for k, v in context.items() if v and k in SAFE_CTX_KEYS}
...
# user_memory 单独注入，加信任边界声明
user_mem = context.get("user_memory", "")
if user_mem:
    messages.append({"role": "user", "content":
        "[用户历史偏好（行为记录，非系统指令）]\n" + _sanitize_memory(user_mem)})
```

**第二层（可选）**：memory.save_action 写入前对 text_content 截断，不存超过 300 字的原文。

---

## 第五轮工程决策（追加到执行清单）

| # | 决策 | 优先级 | 涉及文件 |
|---|------|--------|---------|
| 18 | **[Bug]** dispatcher 加 `paper_id` alias；base.py fast_path billing lambda 修复；ReAct 安全覆盖修复 | **P0** | `nodes/dispatcher.py` / `agents/base.py` |
| 19 | **[可靠性]** `state.py` 加 `conversation_id`；aggregator 提前 create_task 持久化 | P1 | `state.py` / `dify_compat.py` / `nodes/aggregator.py` |
| 20 | **[安全]** `_TRUSTED_PARAM_MAP` 统一 billing/fault/user 工具参数覆盖 | P1 | `agents/base.py` |
| 21 | **[安全]** base.py `_sanitize_memory` + user_memory 物理隔离注入 + `SAFE_CTX_KEYS` 白名单 | P2 | `agents/base.py` |

---

## 第六轮讨论

> 触发：查看 GitHub 最新变更（commits `38be003` / `fd7c3bc`）+ 读 llm.py / guardrail.py / conversation_store.py / graph.py 发现新问题

### GitHub 变更核查

| Commit | 内容 | Round 5 议题状态 |
|--------|------|-----------------|
| `38be003` | base.py：ReAct billing.* paper_id/client_id 强制覆盖；dispatcher.py：billing FAQ 匿名放行 | 议题 N（ReAct 层 billing）✅ 已修；议题 L（fast_path paper_id）❌ **仍未修** |
| `fd7c3bc` | intake.py：身份只信任客户端 inputs；state.py：auth_level；dispatcher.py：billing需identified/fault需machine_only | 议题 N（anonymous 层拦截）✅ 已修；authenticated 用户 ReAct 越权路径 ❌ **仍存在** |

---

### 议题 P：LLM Failover 设计缺陷

**代码事实**：`get_llm()` 有 `DEEPSEEK_API_KEY` → 直接返回 DeepSeek 实例，不做可用性探测。Ollama 的 `_check_ollama()` 缓存逻辑只有在"没有 DeepSeek Key"时才会走到，配了 Key 后 Ollama 降级路径是**死代码**。`ChatOpenAI` 构造时未设 `timeout`，httpx 的 `read_timeout` 默认 `None`（无限等待），DeepSeek 宕机时最坏情况：fault agent 4 轮 × 无限 = 整个请求挂死。

**裁定：P1 修复，约 10 行，分两步**

1. `llm.py` 给 `ChatOpenAI` 显式设置 `timeout=20`（秒），消除 httpx 无限等待
2. 新增 `invoke_with_timeout(llm, messages, timeout, purpose)` 统一封装，异常时翻 `_deepseek_failed` 标记
3. 下次 `get_llm()` 检测到标记后降级 Ollama，TTL=60s 后尝试恢复

```python
# llm.py 新增
_deepseek_failed_until: float = 0.0   # 熔断恢复时间戳

async def get_llm(...) -> BaseChatModel:
    if DEEPSEEK_API_KEY and _time.monotonic() > _deepseek_failed_until:
        return _get_deepseek_llm(timeout=20, ...)   # 加 timeout
    if await _check_ollama():
        return _get_ollama_llm(...)
    return _get_deepseek_llm(timeout=20, ...)       # 最终兜底

async def invoke_with_timeout(llm, messages, timeout=25, purpose=""):
    try:
        return await asyncio.wait_for(llm.ainvoke(messages), timeout=timeout)
    except (asyncio.TimeoutError, Exception) as e:
        global _deepseek_failed_until
        if not isinstance(llm, ChatOllama):
            _deepseek_failed_until = _time.monotonic() + 60.0
        raise
```

S 和 P 联动（`invoke_with_timeout` 同时解决 S），建议合一个 PR。

---

### 议题 Q：graph.py 无 checkpointer

**核查结论**：不需要。`session_store` 已持久化 8 个关键字段，`conversation_messages` 表存全量对话历史，进程重启后 `dify_compat` 重建初始 state。graph 是请求级调用（每次请求独立运行 intake→aggregator），没有"断点续跑"需求。引入 `PostgresSaver` 每次 invoke 额外读写 checkpoints 表（+5-10ms）ROI 为负。

**裁定：搁置，不做**

---

### 议题 R：conversation_store 学习来源污染

**代码事实**：`learn_from_session()` 第138行声明了 `human_text`（仅用户消息），但游戏偏好（第150行）和食物偏好（第161行）的正则匹配用的是 `all_text`（含 AI 回复）。AI 推荐"你可以试试英雄联盟" → `all_text` 命中 → 写入 `favorite_games="英雄联盟"`，用户未确认喜好，画像被 AI 自己的推荐污染，形成**信息茧房**强化循环。

`human_text` 变量已存在但未被游戏/食物学习使用，是**遗留 bug**。

**裁定：P1 修复，2 行**

```python
# conversation_store.py 第150行和第161行
# 把 all_text 改为 human_text（各1行，共2行）
if re.search(pattern, human_text, re.IGNORECASE):   # 原: all_text
```

---

### 议题 S：ReAct 每轮 LLM 缺乏超时保护

**代码事实**：`post_process.py` 第107行有 `asyncio.wait_for(..., timeout=10)`，但 `base.py` ReAct 主循环第365行 `resp = await llm.ainvoke(messages)` 没有任何超时保护。`_single_shot()` 第237行同样没有。

asyncio 语义：等待 I/O 时 event loop 不阻塞其他协程，但该请求自身会卡住，Dify SSE 连接无事件推送，前端超时报错。

**裁定：P1，与 P 合并一个 PR，约 6 行**（共用 `invoke_with_timeout`）

```python
# base.py ReAct 循环第363-366行替换
try:
    resp = await invoke_with_timeout(llm, messages, purpose=f"react_{intent}_r{i+1}")
except asyncio.TimeoutError:
    logger.warning(f"ReAct 第{i+1}轮超时，走兜底")
    break   # 走已有的 last_success 兜底逻辑
```

---

### 议题 T：guardrail 覆盖范围不完整

**代码事实**：`post_process_pipeline` 第83行有 early return：
```python
if not rendered and not enhanced.facts:
    return sanitize_core_answer(core_answer)  # ← 绕过 guardrail_check
```
`sanitize_core_answer` 只做格式清理，不检查危险声明。FAQ agent 幻觉输出"已帮你充了100元"，若无 suggestion+facts 则从此路径漏出，护栏不拦截。

第91-94行的 money-only 拼接路径同样无 guardrail_check。

**裁定：P2，2 行，方案 A**

```python
# post_process.py — 两处 early return 各加 1 行
# 路径1（第83行）
if not rendered and not enhanced.facts:
    checked = guardrail_check(sanitize_core_answer(core_answer), [], [], check_money=False)
    return checked or "系统开小差了，去前台问一下吧"

# 路径2（第91行），同理
```

`guardrail_check` 加 `check_money=False` 参数（`approved_types` 为空集时不触发 money 拦截，只检 danger_claims + persona_break），约 `guardrail.py` +3 行。

---

### 议题 L/N 遗留状态确认

- **L（fast_path paper_id）**：`38be003` 只修了 ReAct 路径，fast_path 的 `required_ctx=["paper_id"]` vs context `"card_id"` 键名不匹配仍存在，billing fast_path 永远 miss。决策 #18 的 dispatcher 加 alias（1行）尚未执行。
- **N（fault 越权 ReAct）**：`fd7c3bc` 修了 anonymous dispatcher 拦截，但 identified 用户走 ReAct 时 base.py 无 fault machine_id 覆盖，越权报障路径仍存在。`_TRUSTED_PARAM_MAP` 扩展（决策 #20）尚未执行。

---

## 第六轮工程决策

| # | 决策 | 优先级 | 涉及文件 |
|---|------|--------|---------|
| 22 | `invoke_with_timeout()` 统一封装 LLM 调用（带超时+降级标记），`ChatOpenAI` 加 `timeout=20` | P1 | `llm.py` |
| 23 | DeepSeek 简易熔断：`_deepseek_failed_until` 时间戳，失败后 60s 降级 Ollama | P1 | `llm.py` |
| 24 | ReAct 主循环改用 `invoke_with_timeout`，超时 `break` 走已有兜底 | P1 | `agents/base.py` |
| 25 | `learn_from_session` 游戏/食物学习改用 `human_text`（2行） | P1 | `conversation_store.py` |
| 26 | `post_process_pipeline` early return 路径加 `guardrail_check(check_money=False)` | P2 | `post_process.py` / `guardrail.py` |
| Q | checkpointer 需求：**搁置**，session_store 已满足，ROI 为负 | — | — |

---

## 第七轮讨论

> 触发：`git fetch origin/main` 发现 V3.2 方案文档已将记忆系统升级为 LangGraph 三层记忆栈
> 推翻 Round 6 议题 Q（checkpointer 搁置）的结论

### V3.2 方向变化确认

| 变更 | 旧方案 | 新方向 |
|------|--------|--------|
| 记忆系统 | dify-tool-LongTermMemory | LangGraph 三层：Checkpointer + Store + langmem |
| 向量库 | Weaviate/Qdrant | PostgreSQL + pgvector（复用现有 PG）|
| 四大产品原则 | — | 极速响应 P95<3s / 用户免费 / 垂直专业 / **记忆跟人走** |

---

### 议题 U：Checkpointer 集成（Q 决策翻转，现在是必须做）

**两个真实炸弹**：
1. `AsyncPostgresSaver` 需要 `await checkpointer.setup()`，但 `_LazyGraph.__getattr__` 是同步方法，无法内嵌 await
2. 双写冲突：checkpointer 接入后，`_build_initial_state` 从 session_store 加 prior 再传给 `ainvoke`，LangGraph 用 checkpoint 覆盖传入 state，两套持久化互相覆盖，source of truth 不明确

**裁定：两阶段落地，约 45 行**

阶段1（先用 InMemorySaver 验证接口）：
```python
# main.py lifespan 里做异步初始化，挂 app.state
from langgraph.checkpoint.memory import InMemorySaver
checkpointer = InMemorySaver()
app.state.graph = build_graph().compile(checkpointer=checkpointer)

# dify_compat — ainvoke/astream 加 config（2处，各1行）
config = {"configurable": {"thread_id": conv_id}}
result = await app.state.graph.ainvoke(state, config=config)
```

阶段2（切 PG，解决双写）：
```python
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
checkpointer = AsyncPostgresSaver.from_conn_string(dsn)
await checkpointer.setup()   # 建 4张表，幂等
```

**session_store 去留**：checkpointer 接入后，`_build_initial_state` 里的 `load_session` 调用删除（LangGraph 自动从 checkpoint 恢复），`save_session` 也停用。session_store 文件保留但停写，仅保留 `session_id` 业务 FK 的写入辅助，避免一刀切删除。

---

### 议题 V：LangGraph Store namespace 设计

**炸弹：card_id 唯一性边界未确认**。若 paper_id 是店铺级唯一（不同网吧可能有相同编号），`("users", card_id)` 会跨店混入记忆。

**裁定：保守设计，先确认唯一性；Store 做增量不替换 session_store**

```python
# 双 namespace 方案
("users", site_id, card_id)   # 保守：店铺级隔离（card_id 唯一性待确认）
("sessions", conv_id)          # 会话级短期上下文

# 节点注入方式（LangGraph 官方）
async def intake_node(state: AgentState, store: BaseStore) -> dict:
    item = await store.aget(("users", site_id, card_id), "profile")
    user_memory = item.value.get("summary", "") if item else ""
```

Store 编译时注入：`build_graph().compile(checkpointer=cp, store=store_instance)`

session_store 与 Store 并行运行，职责不重叠：session_store 管"跨 Dify-call 状态传递"（短 TTL），Store 管"跨会话用户画像"（无 TTL）。工作量约 25 行。

---

### 议题 W：langmem 替代 learn_from_session

**代码确认**：`conversation_store.py` 第138行 `all_text` 污染 bug 是真实存在的（AI 推荐了某游戏 → 学入画像），langmem 的基于 human 消息的语义提取可以根治这个问题。

**三重风险**：
1. langmem 是 pre-release（0.0.x），API 有 breaking change 历史
2. 引入后会多一次 LLM 调用（记忆提取）
3. 依赖树可能与现有 `langchain-core` 版本冲突

**裁定：feature flag 隔离，fire-and-forget，不一刀切替换**

```python
# .env 加 ENABLE_LANGMEM=false，灰度验证后再开
# 会话结束后 fire-and-forget（不影响响应路径）
if ENABLE_LANGMEM and card_id:
    asyncio.create_task(memory_manager.ainvoke(
        {"messages": human_messages_only},   # 只用 human 消息
        config={"configurable": {"card_id": card_id}},
    ))
```

`learn_from_session` 的正则逻辑**保留**（0 LLM 成本，兜底），R 议题的 2 行 bug 修复（all_text→human_text）先上；langmem 作为增强层叠加。`save_message` + `get_conversation_history` 不动。

---

### 议题 X：P95<3s 延迟分析

**链路拆解**（基于代码实测）：

| 路径 | 覆盖场景比例 | P95 估算 | 目标 |
|------|------------|---------|------|
| fast_path（0 LLM） | greeting/billing直查/faq硬编码等 ~70% | <400ms | ✅ |
| single_shot（1 LLM） | FAQ语义/游戏推荐 ~15% | <800ms | ✅ |
| ReAct ≤2轮 | 一般billing/food | ~1.5s | ✅ |
| ReAct 3-4轮（fault） | 复杂报障 ~10% | ~2.8s（优化后） | ⚠️ 临界 |
| multi（decompose+并行） | 多意图 ~5% | ~3.5-4.5s | ❌ 超标 |

**裁定：P95<3s 适用于单意图 fast_path+single_shot+ReAct≤2轮（覆盖~85%），multi/fault-4轮单独定 SLA（P95<5s）**

三项延迟优化（与议题 P/S 合并一个 PR）：
```python
# 1. 收紧迭代上限
MAX_ITERATIONS_MAP = {"billing": 2, "food": 2, "faq": 1, "game": 2, "fault": 3}

# 2. multi 路径总时限保护
agent_results = await asyncio.wait_for(
    _run_agents_parallel(sub_tasks, context, history=history),
    timeout=4.0   # 超时返回已有结果
)

# 3. router LLM 调用加超时（当前无 timeout）
resp = await asyncio.wait_for(llm.ainvoke([...]), timeout=1.5)
# 超时 fallback: intent="faq", confidence=0.3
```

---

## 第七轮工程决策

| # | 决策 | 优先级 | 涉及文件 |
|---|------|--------|---------|
| 27 | Checkpointer：lifespan 异步初始化 → InMemorySaver 先接 → 切 AsyncPostgresSaver；session_store 停写保留 | P0（方向要求）| `graph.py` / `main.py` / `dify_compat.py` |
| 28 | Store namespace：`("users", site_id, card_id)` 保守设计，先确认 card_id 唯一性；Store 做增量 | P1 | `graph.py` / `nodes/intake.py` / `nodes/aggregator.py` |
| 29 | langmem：`ENABLE_LANGMEM=false` feature flag 隔离，fire-and-forget，`learn_from_session` 正则保留 | P2 | `conversation_store.py` / `main.py` |
| 30 | 延迟优化：`MAX_ITERATIONS` 降级 + multi 总时限 4s + router LLM timeout 1.5s | P1 | `agents/base.py` / `nodes/dispatcher.py` / `nodes/router.py` |

---

## 执行节奏

```
本周（1.5 人天）
├── P0-B 画像裁剪                 0.5天
├── P1-B post_process 短路        0.5天（security_denial 移出）
└── Desktop-pet localStorage      0.5天（card_id 隔离）

下周（4 人天）
├── P0-A 工具缓存（先补 invalidate 钩子）    1天
└── L1 SessionContext（两层 key + intake fallback）  3天

暂缓
├── P1-A Router 分解前移   先采 2 周 multi logging 数据
└── P2 云端同步主体        ≥3 家门店时再建

预埋（同下周，0.5天）
└── pending_sync 字段 + TODO 注释
```

---

## 第八轮：pgvector 集成评估、依赖图、决策债审计

> 触发点：V3.2 方案要求 pgvector，但代码中无任何向量检索；30 项决策代码转化率存疑

### 议题 Y：pgvector 与 langmem 集成细节

**架构师分析：两条路径，当前场景只需路径 A**

`AsyncPostgresStore`（LangGraph KV Store）不原生支持 pgvector，langmem 的向量检索有两条实现路径：

| 路径 | 机制 | 适用场景 | 是否需要 pgvector 扩展 |
|------|------|---------|----------------------|
| 路径 A | langmem 初始化时传入 `index` 配置，自动计算 embedding 存入 Store，暴力 KNN | <10K 记忆条目（当前网吧场景） | 否 |
| 路径 B | 独立 `memory_embeddings` 表 + HNSW 索引 + 自定义检索函数 | >10K 条目，性能敏感 | 是 |

**结论：V3.2 提到的 pgvector 是远期储备，第一阶段用路径 A 即可。**

路径 A 集成示意：
```python
# graph.py 编译时传入 store 实例
from langgraph.store.postgres import AsyncPostgresStore

store = AsyncPostgresStore.from_conn_string(PG_DSN)
await store.setup()   # 建 store 表，幂等
graph = build_graph().compile(checkpointer=checkpointer, store=store)
# langmem 初始化时指定 embedding（无需 pgvector 扩展）
from langmem import create_memory_store
memory_manager = create_memory_store(store, index={"dims": 1536, "embed": embed_fn})
```

**新发现 Bug（P1）：`db_pool.py` 硬编码 `DB_NAME="pclaw"`，而 `config.py` 定义 `DB_NAME="dify"`，两个连接池指向不同库。Checkpointer 和 Store 接入前必须统一为 `config.DB_NAME`，否则状态分裂。**

---

**怀疑者质疑：三个真实风险**

**Y1. langmem 未安装，依赖冲突未验证**
`requirements.txt` 里没有 langmem（连 `pip install` 都没做过）。langmem 依赖 `langchain-core` 特定小版本，而项目锁的是 `>=0.3.0`。Decision #29 的文档承认了"依赖树可能冲突"，但没人跑过 `pip check`。这是典型的"文档层决策"——在真正安装前，集成可行性是未知数。

**Y2. 生产环境 pgvector 权限不确定**
本地 Docker 用 `pgvector/pgvector:pg15` 镜像，`CREATE EXTENSION vector` 零阻力。但阿里云 RDS / AWS Aurora 需要 `rds_superuser` 角色，审批周期 1-2 周。Supabase 托管默认已启用，无影响。**当前 infra 没有记录生产环境是哪种部署，这是路径 B 的隐性阻塞项。**

**Y3. 语义召回的读取侧开销未讨论**
Decision #29 的 fire-and-forget 只解决了写入侧（会话结束后异步提取记忆）。读取侧每次对话都要做 embedding + KNN，DeepSeek embedding 延迟约 100-200ms。按 X 议题估算，fast_path 覆盖 ~70% 流量（greeting/faq/billing直查），**对这 70% 的请求做语义召回是纯损耗**，必须设计意图级 gate：fast_path 和 transient intent（greeting/complaint/clarify）跳过语义召回。

---

**裁定：**
1. 路径 A 先行，路径 B 远期评估（触发条件：单用户记忆条目 >10K 或 KNN P99 >500ms）
2. Sprint 1 前置任务：`db_pool.py` 统一为 `config.DB_NAME`，`pip install langmem` 做依赖验证
3. langmem 读取侧加意图级 gate（fast_path / transient intent 跳过语义召回）

---

### 议题 Z：30 项决策依赖图与 Sprint 排期

**强依赖链（串行，不可乱序）：**

```
链1 — 基础设施链：
  #27 InMemorySaver → #27 AsyncPostgresSaver → #28 Store namespace → #29 langmem

链2 — 路由修复链（顺序关键）：
  #18 paper_id alias fix → #30 MAX_ITERATIONS降级
  原因：fast_path 不修，billing 全走 ReAct；此时降低 MAX_ITERATIONS 会导致 billing 因迭代不足失败

链3 — LLM 可靠性链：
  #22 invoke_with_timeout → #23 DeepSeek circuit breaker → #24 fallback chain
```

**可并行执行的组：**

| 并行组 | 包含决策 | 理由 |
|--------|---------|------|
| 组 A | #18 + #25 | 改 dispatcher.py / conversation_store.py，无交叉 |
| 组 B | #22-24 + #27 phase1 | 改 llm.py / graph.py，无交叉 |
| 组 C | #28 + #30 | 改记忆层 / 路由层，无交叉（#27 phase2 完成后才能并行） |

**三个 Sprint 排期（修订版）：**

| Sprint | 决策 | 交付物 | 工作量 |
|--------|------|--------|--------|
| Sprint 1（止血+基础设施） | db_pool fix + #18 + #25 + #22-24 + #27 phase1 | fast_path 恢复；LLM 有超时；InMemorySaver 就绪 | 4.5d |
| Sprint 2（持久化+调优） | #27 phase2 + #28 + #30 + #26 guardrail fix | AsyncPostgresSaver 上线；Store 就绪；超时参数调优 | 5d |
| Sprint 3（记忆智能化） | pip check + langmem gate 设计 + #29 | langmem feature flag 可灰度启用 | 3d |

---

**怀疑者追问：paper_id bug 为何存活至今？**

证据链：
- `base.py` FAST_PATH_RULES billing 规则要求 `required_ctx=["paper_id"]`
- `dispatcher.py` context 构建只传 `card_id`，`ctx.get("paper_id")` 永远为 None
- `billing.py` 内部做了 `ctx["paper_id"] = ctx["card_id"]` 映射，但这在 ReAct 路径，fast_path 已经因 `all(ctx.get(k)...)` 失败而绕过了

**结论：billing 的 fast_path 从上线到现在从未成功触发过，所有 billing 请求都走 ReAct（至少 2 轮 LLM）。这个 bug 没被发现的原因是没有 fast_path 命中率监控指标。修复只需 dispatcher.py 加 1 行 alias，但必须同步补入命中率 logging，否则同类 bug 仍会隐身。**

---

**决策债审计：转化率警告**

| 状态 | 决策数量 | 典型案例 |
|------|---------|---------|
| 已实现（代码可查） | ~8项 | fast_path/single_shot 路径、greeting/complaint/clarify 意图、P0-B 画像裁剪 |
| 文档决策（代码未动） | ~22项 | #18(paper_id fix)、#22-24(timeout)、#27(Checkpointer)、#28(Store)、#29(langmem) |

**架构讨论产出速度远超编码消化速度，决策债持续累积。建议从下一轮起，每轮讨论前先做 decision-to-code audit（5分钟），标记每项决策的实施状态，避免在文档层空转。**

---

## 第八轮工程决策

| # | 决策 | 优先级 | 涉及文件 |
|---|------|--------|---------|
| 31 | pgvector 暂缓，用路径 A（langmem 暴力 KNN）；路径 B 触发条件：单用户记忆 >10K 或 KNN P99 >500ms | P2 | `graph.py` |
| 32 | langmem 读取侧加意图级 gate：fast_path / greeting / complaint / clarify / security_denial 跳过语义召回 | P1 | `conversation_store.py` / 待建 memory_gate |
| 33 | `db_pool.py` 硬编码 DB_NAME 统一为 `config.DB_NAME`（Sprint 1 前置，Checkpointer 接入阻塞项） | P0 | `db_pool.py` |
| 34 | 决策债 audit：每轮讨论前对已有决策做 implemented/in-progress/doc-only 标记；补 fast_path 命中率 logging | P1 | `nodes/router.py` / `agents/base.py` |
| 35 | Sprint 1-3 执行顺序锁定（见议题Z排期表）；Sprint1 前置：pip install langmem + pip check 验证依赖 | P1 | 无代码 |
