# Engine 覆盖率 baseline (task:#432)

记录 `engine/nodes/dispatcher.py` / `engine/nodes/router.py` / `engine/intent_cache.py`
的单测覆盖率，供后续重构（如邓晖 W3 S1 / 5/20 dispatcher 大改）对比保不退化。

## 一、怎么跑

```bash
cd langgraph-server

# 安装测试依赖（首次或更新后）
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt

# 跑覆盖率（默认 pytest-randomly 已激活；codex #13 要求随机顺序挡测试间隐式依赖）
DB_PASSWORD=dummy REDIS_PASSWORD= \
REDIS_HOST=127.0.0.1 REDIS_PORT=1 \
MENU_API_URL=http://dummy LANGGRAPH_API_TOKEN=dummy \
.venv/bin/python -m pytest \
  tests/test_router.py tests/test_dispatcher_unit.py tests/test_intent_cache.py \
  --cov=engine.nodes.router --cov=engine.nodes.dispatcher --cov=engine.intent_cache \
  --cov-report=term-missing -q

# 如果想稳定顺序排查 flaky，加 -p no:randomly
```

环境变量都设了 dummy 值，避免 `core/config.py` 启动校验报错。
`REDIS_HOST=127.0.0.1 REDIS_PORT=1` 是给可能存在的 `tests/conftest.py`
care_simple autouse fixture 快速失败兜底（详见 §5.1）。

## 二、Baseline（2026-05-15，merge origin/main 之后）

| 文件 | Stmts | Miss | Cover | 未覆盖行（说明） |
|---|---:|---:|---:|---|
| `engine/nodes/dispatcher.py` | 235 | 53 | **77%** | 27-61（`_capture_unresolved` 体——`test_dispatcher_capture.py` 测纯函数侧）；135-137（multi_policy import 失败兜底）；153-161（`_record_policy_history` 写库分支）；309 / 320-322 / 326 / 332-336 / 342-344 / 348-350 / 358-360 / 362 / 371-373（`_try_start_guidance` 各路 error 早返——`test_dispatcher_fault_guidance.py` 测） |
| `engine/nodes/router.py`     | 162 | 45 | **72%** | 116-119 / 134-159（`register_app_router_config` + `_ensure_seed_loaded` 体）；219-237（`_build_router_system` 体）；361 / 396-406（学习兜底分支） |
| `engine/intent_cache.py`     |  84 | 27 | **68%** | 37-67（`load_from_redis` 体——Redis I/O，跳过）；115（empty `_evict` 早返）；128-129（Redis 淘汰失败 warn） |
| 合计 | 481 | 125 | **74%** | |

**145 个测试用例，0.35s 完成**（含 `pytest-randomly` 随机顺序）。

## 三、目标线（保不退化）

| 文件 | 当前 | 不退化下限 | 触发什么时候用 |
|---|---:|---:|---|
| `dispatcher.py`  | 77% | **≥ 60%** | 5/20 邓晖改 dispatcher 后 |
| `router.py`      | 72% | **≥ 70%** | 后续动 router 时 |
| `intent_cache.py`| 68% | **≥ 60%** | 加锁 / 改持久化策略时 |

**5/20 工作流**：
1. 邓晖改完 dispatcher 后，重跑上面那条 pytest 命令
2. 对比 dispatcher 覆盖率：如果 < 60%，说明改完有新增分支没覆盖到，要补单测
3. router 不在 5/20 改动范围，应该不退化

## 四、测试设计原则

为了让 5/20 邓晖改内部实现时**单测不大批量重写**，新单测遵守：

1. **测节点契约（input state → output dict），不测内部调用顺序**
   - ❌ 错误写法：mock 内部函数、断言 `get_llm` 被调用 N 次、断言 prompt 字面值
   - ✅ 正确写法：mock `core.llm.get_llm` 返回 fake LLM、调 `dispatcher_node(state)` → 断言输出 state 的 `agent_results` 字段结构

2. **router 优先纯关键词路径**（stage 0a-0f），不 mock 任何东西
   - 100% 字符串输入输出，规则改了测试自动跟随

3. **mock 颗粒度限制在模块边界**
   - 只 mock `engine.nodes.router.get_llm`、`engine.nodes.dispatcher.run_skill_agent` 这种"出门"的依赖
   - 不 mock 同模块内部函数（除非要测分发逻辑本身）

4. **真测，不自证型**（codex review 教训）
   - cache 校验用真实错值灌入 + 断言被矫正，不用 `lookup=None` 让 cache 分支永不命中
   - LLM 路径名叫 "falls_to_llm" 必须 `assert_awaited_once()` LLM 真被调
   - guidance 测试不直接 mock `_try_start_guidance`，而是 mock 最底层 IO 跑全链路

## 五、已知问题

### 5.1 conftest.py care_simple autouse fixture 兼容性

如果环境里 `tests/conftest.py` 存在 care_simple 的 autouse Redis flush fixture
（v0.4 patch 引入），无 Redis 时它走 try/except 兜底，但 redis-py 自带 3 次连接重试，
**单次 connect-refused 耗时 ~8.9s**，按 setup/teardown 各跑一次 → 每个 test 约
**17s 额外开销**。

**本套新单测的 workaround**：在文件头声明同名 fixture override 掉它（pytest 标准
fixture 覆盖机制），并**真实**清理 intent_cache 模块状态 + 设 SKILLS_DIR：

```python
@pytest.fixture(autouse=True)
def _reset_care_state():
    from engine import intent_cache as _ic
    from engine import skill_loader as _sl
    from engine.nodes import router as _r
    _ic._mem_cache.clear()
    _ic._mem_ts.clear()
    _ic._loaded = True       # 跳过 load_from_redis
    _r._seed_loaded = True   # 跳过 _ensure_seed_loaded
    if _MOII_SKILLS_DIR.exists():
        _sl.set_skills_dir(_MOII_SKILLS_DIR)
    yield
    ...  # 清空回去
```

`test_router.py` / `test_dispatcher_unit.py` / `test_intent_cache.py` 都用这个。
codex review #10：空 `yield` 是隐形地雷——未来共享 fixture 加进来会被静默跳过。

### 5.2 router 死代码（已清除）

~~`router.py` 有段"短消息换话题用 cache"路径在当前代码流下不可达~~

PR #144（删除 PR #124 P2 review 标记的死代码）已删除：进入 `if len(q) <= 15:` 分支时 `cached_intent` 恒 None
（cache 命中的短消息都在阶段1 `if cached_intent:` 提前 return —— 无连接词 0.95 /
有连接词+其他意图 multi / 有连接词+无其他+短 0.95；唯一 fall-through 路径要求
`len > 15`，与 `len <= 15` 互斥）。原"短消息换话题"(0.9) 和"沿用 last_intent"(0.75)
两个 return 分支均不可达，整块删除，短消息无显式 followup 词直接落 LLM 兜底。
回归：merge origin/main（含 PR #141 `_log_decision` 决策源日志）后 `test_router.py` 84/84 PASS。
解冲突时保留全部活路径 `_log_decision`，仅删死 fallback 块连带其 short_topic_switch /
short_followup 两条不可达 `_log_decision`。（原 followup-vs-cache 的 pre-existing fail 已在 main 修复。）

## 六、新增测试统计

| 文件 | 测试数 | 主要分支覆盖 |
|---|---:|---|
| `test_router.py` | 82 | _normalize / stage 0a-0f / cross-intent 跨 app 过滤（codex #1）/ 包间规则（codex #3）/ cache hit + 连接词 / LLM 路径 + JSON 异常 / 关键词学习 / 上下文剥离 / **reverse-cache-override（codex #2）** / **真实纠正句（codex #4）** |
| `test_dispatcher_unit.py` | 52 | 纯函数 / `_decompose_intents` 4 边界 / `_run_agents_parallel` 异常 / `_maybe_attach_policy` 4 分支 / dispatcher_node 14 个 intent / **anon+fault+machine 顺序（codex #6）** / **guidance 全链路（codex #5）** / **policy_history 早返回不污染（codex #7）** / **multi 透传断言（codex #8）** / **run_skill_agent 抛错传播（codex #11）** / **success=false 透传（codex #11）** |
| `test_intent_cache.py` | 9 | lookup 子串匹配 + 长度优先 / learn 写内存 + Redis / 短词过滤 / Redis 挂兜底 / **asyncio.gather 并发不抛（codex #12）** / **并发触发 _evict 不 KeyError（codex #12）** |

## 七、codex review 修复对照（PR #124）

PR #124 第一轮提交后，codex 两轮 review 出 13 条 actionable，全部已修：

| # | Codex finding | 修复方式 |
|---|---|---|
| 1 | cross-intent 跨 app intent 校验缺失（生产 bug） | `router.py` 加 `target not in valid_intents continue` + bot8p 测试 |
| 2 | reverse-cache-override 用 lookup=None 假测 | 真实灌 `_mem_cache["还有吗"]="food"` 断言 followup 沿用 |
| 3 | 包间多少钱误判 billing（生产 bug） | `_CROSS_INTENT_RULES` 加 "包间" + 测试 |
| 4 | negation 不是X而是Y 无断言 | 真实句 + cache 旧值 + assert 走 LLM |
| 5 | guidance FSM 全 mock 自证型 | 加 `test_guidance_full_chain_only_lowest_mocks` |
| 6 | 匿名 fault + machine_id 顺序敏感 | 加 `test_anon_fault_with_machine_id_early_returns_not_guidance` |
| 7 | policy_history 早返回不污染没断言 | 加 3 个 `record_spy.assert_(not_)called` 测试 |
| 8 | multi 透传 last_msg/context 没断言 | 改造 `test_multi_dispatch_passes_*_through` 断言透传 |
| 9 | falls_to_llm 没 assert LLM 真被调 | 加 `fake_llm.ainvoke.assert_awaited_once()` |
| 10 | 空 `_reset_care_state` 是隐形地雷 | fixture 改成做真实 intent_cache + SKILLS_DIR 清理 |
| 11 | 错误路径覆盖（agent 抛错 / success=false）| 加 2 个错误路径测试 |
| 12 | intent_cache 并发安全 0 测试 | 新建 `test_intent_cache.py` 加 2 个并发 baseline |
| 13 | 测试随机顺序 + cache 隔离缺失 | `pytest-randomly` + fixture 真实清理 |
