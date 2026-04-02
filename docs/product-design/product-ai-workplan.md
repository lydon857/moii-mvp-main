# 产品 AI 工作计划 — v4.2 方案实施（适配 LangGraph 架构）

> **目标**：将 v4.2 设计方案落地为可运行代码
> **基准**：当前 LangGraph server 已具备工具编排 + 快速路径 + 单次推理 + 成本追踪
> **注入点**：`aggregator.py`（拿到 agent answer + tool_calls 后做增强）

---

## 一、注入点分析

### 当前数据流

```
Dify → /v1/agent/chat
  → dify_compat._build_initial_state (加载 session)
  → compiled_graph.ainvoke
       intake (身份解析 + 画像加载)
       → router (意图路由)
       → dispatcher (Agent 分派)
            → agents/base.py
                 fast_path  → {"answer": str, "tool_calls": list}
                 single_shot → {"answer": str, "tool_calls": list}
                 react       → {"answer": str, "tool_calls": list}
       → aggregator ← 🔥 pipeline 注入点
            拿到: answer + tool_calls + state(intent/user_memory/features)
            输出: response (增强后的最终回复)
  → dify_compat (save_session + 返回)
```

### 为什么在 aggregator 注入

| 选项 | 优缺点 |
|------|--------|
| ❌ agents/base.py 各路径出口 | 3 条路径分别插入，代码分散，维护难 |
| ❌ dify_compat 返回前 | 拿不到 intent/tool_calls，只有最终文本 |
| ✅ **aggregator** | 拿到完整信息：answer + tool_calls + intent + user_memory + session_id |

aggregator 当前已有：answer 提取、多 Agent 融合、memory.save_action。pipeline 加在 answer 确定之后、return 之前。

---

## 二、实施阶段

### Phase 1：核心骨架（Day 1）

搭建 3 个核心模块的接口和数据结构，跑通最小闭环。

| 任务 | 文件 | 内容 | 验收标准 |
|------|------|------|---------|
| 1.1 | `decision_engine.py` 新建 | 评分函数 + 过滤 + 互斥 + 冷却 + TopK | 给定 mock suggestions，输出正确的 approved 列表 |
| 1.2 | `reply_enhancer.py` 新建 | billing 场景增强（facts + suggestions + features） | 给定余额工具结果，输出结构化 JSON |
| 1.3 | `suggestion_templates.py` 新建 | 模板定义 + 渲染 + 过期检查 | 过期模板返回 None，正常模板返回文案 |
| 1.4 | 单元测试 | 3 个模块的核心函数测试 | 全部通过 |

**Phase 1 完成 = 增强器→决策→模板 链路可独立运行（不接入 LangGraph）**

---

### Phase 2：护栏 + Pipeline + 接入 aggregator（Day 2）

在 aggregator 中注入 pipeline，串通完整链路。

| 任务 | 文件 | 内容 | 验收标准 |
|------|------|------|---------|
| 2.1 | `guardrail.py` 新建 | 分级护栏（money 硬拦截 + 数字校验 + 人设校验 + sanitize） | money 越权返回 None，人设破坏记录日志 |
| 2.2 | `post_process.py` 新建 | 统一 pipeline 入口（enhance → decide → template → LLM → guardrail） | 接收 core_answer + tool_results + state → 输出增强回复 |
| 2.3 | `nodes/aggregator.py` 修改 | answer 确定后调 `post_process_pipeline` | "查余额"回复包含剩余时长 + 建议 |
| 2.4 | `state.py` 修改（如需） | 确保 tool_calls 从 agent_results 中可提取 | tool_results 在 aggregator 中可见 |
| 2.5 | 集成测试 | 通过 `/v1/agent/chat` 端到端测试 | billing 场景有衍生计算 + 建议 |

**注意**：`agents/base.py` 不改。pipeline 不在 agent 内部注入，而在 aggregator 统一处理。

**Phase 2 完成 = 查余额返回"还有63块，还能玩8小时，通宵场45块划算"**

---

### Phase 3：全场景增强规则（Day 3）

扩展到 5 个意图的增强规则。

| 任务 | 文件 | 内容 | 验收标准 |
|------|------|------|---------|
| 3.1 | `reply_enhancer.py` 扩展 | game 场景增强（画像联动 + 饮品搭配） | 游戏推荐后带"来杯红牛？" |
| 3.2 | `reply_enhancer.py` 扩展 | food 场景增强（常点推荐 + 余额不足提醒） | "老样子来杯可乐？" |
| 3.3 | `reply_enhancer.py` 扩展 | fault 场景（不做营销，TopK=0 验证） | 报障时不出现任何推荐 |
| 3.4 | `reply_enhancer.py` 扩展 | faq 场景（通宵/办卡轻引导） | 问通宵价格时自然带通宵场建议 |
| 3.5 | `suggestion_templates.py` 扩展 | 补全所有模板（含动态 ID 如 continue_{game}） | 所有 suggestion 都有对应模板 |
| 3.6 | 全场景测试 | 6 个场景端到端 | 每个场景回复质量达标 |

**Phase 3 完成 = 所有意图都有增强回复**

---

### Phase 4：冷却 + 负反馈 + 埋点（Day 4）

运营控制能力。

| 任务 | 文件 | 内容 | 验收标准 |
|------|------|------|---------|
| 4.1 | `decision_engine.py` 完善 | 冷却机制（TTLCache） + cooldown key 双重绑定 | 15分钟内不重复推充值 |
| 4.2 | `decision_engine.py` 完善 | 全局冷却（Master Cooldown） + 白名单穿透 | "别推了"后静默，"有什么优惠"穿透 |
| 4.3 | `decision_engine.py` 完善 | session 推荐次数上限 | 单 session 超 3 次后不再推荐 |
| 4.4 | `cost_tracker.py` 扩展 | suggestion 埋点（shown/dismissed/clicked/converted） | 日志可见 suggestion 追踪数据 |
| 4.5 | 负反馈测试 | "滚""别推了""别推了谢谢" | 24h 全局冷却生效 |

**Phase 4 完成 = 推荐频率可控 + 用户负反馈有应答**

---

### Phase 5：CTR 自调 + Prompt 调优（Day 5）

推荐质量优化。

| 任务 | 文件 | 内容 | 验收标准 |
|------|------|------|---------|
| 5.1 | `decision_engine.py` 完善 | CTR stats 缓存 + 权重自调（保护期+负向 clip） | show>=30 后 CTR 影响排序 |
| 5.2 | 各 Agent prompt 调整 | 补充"如何使用增强信息"说明 | LLM 自然融入 facts 和建议 |
| 5.3 | `guardrail.py` 完善 | 对抗测试（LLM 绕过护栏的 case） | 覆盖率 > 90% |
| 5.4 | Docker 重建 + Dify 联调 | 全链路端到端 | Dify 前端回复质量达标 |

**Phase 5 完成 = 可上线状态**

---

## 二、文件清单

### 新建文件

| 文件 | 行数估计 | Phase |
|------|---------|-------|
| `langgraph-server/reply_enhancer.py` | ~200 | 1+3 |
| `langgraph-server/decision_engine.py` | ~250 | 1+4+5 |
| `langgraph-server/suggestion_templates.py` | ~100 | 1+3 |
| `langgraph-server/guardrail.py` | ~80 | 2+5 |
| `langgraph-server/post_process.py` | ~60 | 2 |

### 修改文件

| 文件 | 改动量 | Phase | 说明 |
|------|--------|-------|------|
| `nodes/aggregator.py` | 中 | 2 | **唯一注入点**：answer 确定后调 pipeline |
| `cost_tracker.py` | 小 | 4 | 扩展 suggestion 埋点 |
| 各 Agent prompt | 小 | 5 | 补充说明（如 facts 如何使用） |
| `agents/base.py` | **不改** | — | pipeline 在 aggregator 统一处理，不在 agent 内部 |

---

## 四、依赖关系

```
Phase 1（骨架）— 独立可测试，不依赖 LangGraph
  ├─ decision_engine.py    ← 核心，接口定义
  ├─ reply_enhancer.py     ← 输出结构依赖 decision 的输入格式
  └─ suggestion_templates.py ← 依赖 decision 的 approved 结果
         ↓
Phase 2（接入）— 唯一改动点：aggregator.py
  ├─ guardrail.py          ← 独立模块
  ├─ post_process.py       ← 串联所有模块
  └─ aggregator.py         ← answer 确定后调 post_process_pipeline
         ↓
Phase 3（扩展）   ← 只扩展 enhancer 和 templates
         ↓
Phase 4（运营）   ← 只扩展 decision_engine
         ↓
Phase 5（调优）   ← 只调参数和 prompt
```

### 模块间调用关系

```
aggregator.py
  └─ post_process.py (统一入口)
       ├─ reply_enhancer.py (增强)
       ├─ decision_engine.py (决策)
       ├─ suggestion_templates.py (渲染)
       ├─ llm.py (LLM 润色，可选)
       └─ guardrail.py (校验)
```

---

## 四、风险与缓解

| 风险 | 概率 | 缓解 |
|------|------|------|
| pipeline 增加延迟 | 中 | 增强器+决策+模板都是纯代码，<5ms；LLM 调用是可选的 |
| LLM 不遵守 prompt（忽略 facts/suggestions） | 中 | 护栏兜底 + money 模板直出不经 LLM |
| Ollama 推理慢导致 pipeline LLM 步骤超时 | 低 | pipeline 有 try/except 降级到 core_answer |
| 冷却/CTR 数据丢失（服务重启） | 低 | 可接受，标注技术债，后续迁 Redis |
| 模板过期推错信息 | 低 | valid_until 强制非空 + 渲染时检查 |

---

## 五、验收标准

### 必须通过的 6 个场景

| # | 场景 | 输入 | 期望输出包含 |
|---|------|------|------------|
| 1 | 查余额（余额低） | "我还有多少钱"（balance=25） | 剩余时长 + 充值建议 |
| 2 | 查余额（夜间） | "余额多少"（22:00, balance=60） | 剩余时长 + 通宵场建议 |
| 3 | 推荐游戏 | "推荐个游戏"（画像有 CS2） | 游戏推荐 + 可能带饮品 |
| 4 | 报障 | "电脑蓝屏"（machine_id=PC017） | 共情+报修，**无任何营销建议** |
| 5 | 负反馈 | "别推了" → "余额多少" | 第二条无任何建议 |
| 6 | 模板过期 | 模拟 recharge valid_until 过期 | 不推充值，回复正常 |

### 性能基线

| 指标 | 目标 |
|------|------|
| pipeline 纯代码部分 | < 5ms |
| 含 LLM 润色 | < 现有延迟 + 1s |
| 不含 LLM（money 直出/无建议） | 0ms 额外开销 |

---

## 六、后续迭代（不在本轮）

| 事项 | 触发条件 |
|------|---------|
| 冷却迁 Redis | 多实例部署 |
| 模板配置化（YAML/DB） | 运营频繁改活动 |
| CTR 探索系数（epsilon-greedy） | CTR 自调启用后观察 |
| 模板文案轮换（3-5条） | 用户反馈"听腻了" |
| 前端 action 按钮 | 前端迭代时 |
| conversion 埋点闭环 | 前端+业务系统配合 |
