# L4 Agent 动作流架构稿 v0.1

> **任务**：MOII-320（P1，5/13 晚截止）
> **作者**：邓晖（@MouXiaoJun，Tech Lead）— **草稿，待 5/14 上午 review**
> **目的**：把 L4 "懂用户"从"对话响应差异"扩展到"主动执行动作"
>
> ## 📚 姊妹文档
>
> | 文档 | 位置 | 关系 |
> |---|---|---|
> | MOII 平台化方案 v1.0 | `docs/plans/current/MOII_平台化方案_v1.0_2026-05-10.md` | L4 AI 个性化养成战略层 |
> | 工作计划 5 月执行清单 | `工作计划/2026-05_MOII执行清单.md` | S1-S4 Demo 场景 |
> | 项目现状分析 v1.0 | `方案文档/项目现状分析_v1.0_2026-05-12.md` | L4 当前 75-80% 框架完成 |
> | langgraph-server/engine/ | 代码事实 | 现有 8 节点编排骨架 |

---

## 0. 结论先行（TL;DR）

**动作流 = LangGraph engine 新增 `action_flow` 节点**（嵌在 dispatcher 之后 / executor 之前），把"系统主动决策做什么"独立成一层。

5 个动作候选（**待 5/14 邓晖拍板**）：
1. **设备调整**（声卡偏好 = #360 第一个动作）
2. **饮食主动推送**（时段 + 偏好驱动）
3. **游戏主动推荐**（连续询问 / 新游戏到货嗅探）
4. **余额主动提醒**（**已实现** — S3 / T7）
5. **偏好学习与确认**（**已实现** — S4 / T11 反向训练）

新做的是 **#1-#3 三个**（#4 #5 已有）。6/15 上线（[MOII-405](../docs/project-management/MOII_邓晖任务清单_2026-05-13.md)）目标 = **5 个动作齐全 + 联动**。

---

## 1. 为什么需要"动作流"（vs 现有架构）

### 1.1 现有 engine 8 节点骨架

```
intake → router → dispatcher → planner → executor → aggregator → responder → (后置 hook)
```

- **dispatcher**：用 LLM 决定"用哪个 skill"
- **executor**：用 LLM 决定"用哪个 tool"
- 全部是**响应式**（用户问 → 系统答）

### 1.2 动作流要解决的问题

**响应式 ≠ 主动**。L4 "懂用户"要求系统在以下场景**主动**：

| 场景 | 响应式做不到 | 动作流要做的 |
|---|---|---|
| 用户没问但余额低 | ❌ 用户问"余额" → 系统答 | ✅ 用户进店打招呼 → 系统主动追加"余额不足，要充值吗" |
| 用户没问但是饭点 | ❌ 用户问"吃啥" → 系统答 | ✅ 18:30 自动推送"该吃饭了，今天吃啥" |
| 用户连续抱怨声音 | ❌ 用户问"调声音" → 系统响应 | ✅ 检测连续 2 条负面评价 → 系统自动调声卡 + 询问"刚调了，怎么样" |

**核心差异**：动作流让系统**主动嗅探上下文**（用户 facts / 时段 / 历史对话 / 设备状态）并决定**是否插入主动动作**。

### 1.3 不是 tool calling，不是 dispatcher 子集

| | tool calling | dispatcher | **action_flow** |
|---|---|---|---|
| 触发 | LLM 决定"我要不要用这个 tool"| LLM 决定"用户问的是哪个 skill" | **规则 + 系统嗅探**决定"我要不要主动插入动作" |
| 时机 | LLM thinking 阶段 | 用户消息进来时 | **用户消息进来 / 周期检查 / 设备事件** |
| 主体 | LLM 主导 | LLM 主导 | **业务规则 + 可选 LLM 辅助** |

---

## 2. 架构设计

### 2.1 新节点位置

```
intake → router → dispatcher → [action_flow] → planner → executor → aggregator → responder
                                ^^^^^^^^^^^^
                                新增
```

**插入点理由**：
- `dispatcher` 后：因为动作流要看 dispatcher 选了哪个 skill 才能决定是否叠加主动动作（避免动作冲突）
- `planner` 前：因为动作流可能新增工具调用（如调声卡），让 planner 一并规划

### 2.2 触发源（3 类）

| 触发源 | 频率 | 例子 |
|---|---|---|
| **用户消息事件**（msg-driven）| 每次用户发消息 | 余额嗅探 / 上次未完话题延续 |
| **周期定时**（timer-driven）| 5min / 1h / 24h | 饭点提醒 / 日报 / 周报 |
| **设备事件**（event-driven）| 桌宠语音错 / 网吧设备告警 | 自动调声卡 / 设备故障提醒 |

5/31 demo 只演 msg-driven（最简单 + 跟 S3 余额提醒已有路径对齐）。timer-driven + event-driven 留 6 月。

### 2.3 动作定义结构

每个动作 = 一个 `ActionDef` Python 类：

```python
# 草稿 — engine/action_flow/base.py（新文件）
from typing import Callable, Optional
from dataclasses import dataclass
from core.state import AgentState

@dataclass
class ActionDef:
    name: str  # "balance_alert" / "food_push" / "sound_adjust" / ...
    priority: int  # 1-10，多个动作同时触发时按优先级排
    cooldown_sec: int  # 防刷屏：同动作 X 秒内不再触发
    trigger_source: str  # "msg" / "timer" / "event"

    # 嗅探阶段：根据 state 决定要不要触发
    detect: Callable[[AgentState], bool]

    # 执行阶段：返回追加到 responder 的内容（可能含 tool_call）
    execute: Callable[[AgentState], dict]  # {"text": "...", "tool_calls": [...]}

    # 反馈阶段（可选）：用户对动作的反应回收
    on_feedback: Optional[Callable[[AgentState, str], None]] = None
```

### 2.4 action_flow 节点流程

```python
# 草稿 — engine/nodes/action_flow.py（新文件）
async def action_flow_node(state: AgentState) -> AgentState:
    # 1. 收集触发的动作（按优先级）
    candidates = []
    for action in REGISTRY.iter_actions(trigger_source="msg"):
        if action.detect(state) and not _is_in_cooldown(action, state):
            candidates.append(action)
    candidates.sort(key=lambda a: -a.priority)

    # 2. 最多触发 1 个动作（5/31 demo 简化版；6 月迭代成多动作组合）
    if not candidates:
        return state

    top = candidates[0]
    result = top.execute(state)  # {"text": str, "tool_calls": list}

    # 3. 注入到 state 让 responder 知道有主动动作要附加
    state["action_flow_output"] = {
        "name": top.name,
        "text": result.get("text", ""),
        "tool_calls": result.get("tool_calls", []),
    }
    state["action_flow_cooldown"][top.name] = _now() + top.cooldown_sec
    return state
```

### 2.5 跟现有节点的关系

| 节点 | 是否要改 | 改什么 |
|---|---|---|
| intake | 不改 | — |
| router | 不改 | — |
| dispatcher | 不改 | — |
| **action_flow** | **新增** | 见 §2.4 |
| planner | 微改 | 如果 `state["action_flow_output"]["tool_calls"]` 不空，合并到 plan |
| executor | 不改 | tool 调用走原 path |
| aggregator | 不改 | — |
| **responder** | 微改 | 检测到 `action_flow_output["text"]` 时把动作文本拼到 LLM 响应前/后 |
| memory_writer | 微改 | 记录动作执行 + 用户反馈，给 `on_feedback` 用 |

**预估代码量**：新增 ~400 LOC + 修改 ~80 LOC ≈ 500 LOC 总（不含 5 个动作的具体实现）。

### 2.6 State 扩展

```python
# core/state.py 加字段
class AgentState(TypedDict):
    # ... 原有 ~30 字段
    action_flow_output: dict | None  # {"name": str, "text": str, "tool_calls": list}
    action_flow_cooldown: dict[str, float]  # {action_name: expire_unix_ts}
    action_flow_history: list[dict]  # [{"name": str, "ts": float, "feedback": str}]
```

跟 [边界分析 §9 决策 1 F6 AgentState 拆](./bot8p_架构边界分析_v1.0_2026-05-12.md#9-决策点已于-2026-05-12-由邓晖锁定) 协同 —— 这 3 个字段进 `AgentStateMoii`（C 端 only），不进 base 也不进 `AgentStateBot8p`。

---

## 3. 5 个动作候选（待邓晖 5/14 拍板）

按当前定的优先级排：

| # | 动作 | 触发源 | 5/31 demo | 6/15 上线 |
|---|---|---|---|---|
| 1 | **设备调整 / 声卡偏好** ([MOII-360](../docs/project-management/MOII_邓晖任务清单_2026-05-13.md)) | event（桌宠语音错 N 次）| ❌ 桌宠未必到位 | ✅ |
| 2 | **饮食主动推送** | timer（饭点 11:00 / 18:00）+ msg（用户提"饿了"）| ⚠️ 仅作彩蛋 | ✅ |
| 3 | **游戏主动推荐** | msg（连续 2 次游戏话题嗅探）| ⚠️ 仅作彩蛋 | ✅ |
| 4 | **余额主动提醒**（已 #T7 实现）| msg（intake 后嗅探）| ✅ S3 演 | ✅ |
| 5 | **偏好学习与确认**（已 #T11 实现）| msg（"记住"模式）| ✅ S4 演 | ✅ |

**5/31 demo 实际只演 #4 / #5**（已实现）。**6/15 完整 5 个**。

---

## 4. 跟工作计划 + bot8p 同步

### 4.1 跟 [工作计划 5 月清单](../工作计划/2026-05_MOII执行清单.md) 同步

| 工作计划 task | 跟动作流的关系 |
|---|---|
| T7 余额主动提醒 | = 动作 #4，**已实现**，复用 |
| T11 用户显式偏好声明 | = 动作 #5，**已实现**，复用 |
| T8 负反馈采集 | = 给动作 #1 / #2 / #3 的 on_feedback callback 提供数据 |

动作流框架建好后，T7/T11 重构成 ActionDef 注册，**不影响已有功能**，只是统一入口。

### 4.2 跟 bot8p 边界一致

bot8p 也会有自己的"动作流"（B 端店长视角，如自动调价格 / 自动调菜单），但**逻辑完全不同**：
- MOII 动作流 = `apps/moii/actions/`（C 端用户视角）
- bot8p 动作流 = `apps/bot8p/actions/`（B 端店长视角）

**底座** `engine/nodes/action_flow.py` + `engine/action_flow/base.py` **app-aware**，每个 app 注册自己的 ActionDef。

这跟 [bot8p 边界分析 §3 4 层架构](./bot8p_架构边界分析_v1.0_2026-05-12.md#3-推荐架构4-层边界) 一致 —— action_flow 是 **L2 节点实现层共用框架**，但 **L3 应用业务层每 app 独立动作集**。

---

## 5. 实现节奏（待 5/14 上午 review 确认）

| 时间 | 任务 | 关联 task |
|---|---|---|
| 5/14 上午 | 本架构稿 v0.1 → v1.0 review + 跟 5/19 5-vip / F6 节奏对齐 | — |
| 5/15 - 5/17 | L4 长期记忆 + 隐式采集 prototype（[MOII-323](../docs/project-management/MOII_邓晖任务清单_2026-05-13.md)）— 为动作流提供数据 | #323 |
| 5/19 - 5/20 | engine/nodes/action_flow.py + ActionDef base + 注册框架（不含具体动作）| 在 F6 / 5-vip 合完之后 |
| **5/20** | **动作 #1 声卡偏好实现**（[MOII-360](../docs/project-management/MOII_邓晖任务清单_2026-05-13.md)）| #360 |
| 5/21 - 5/22 | 把 T7 / T11 重构进 ActionDef 框架（不破坏现有功能）| — |
| 6/1 - 6/14 | 动作 #2 / #3 实现 + 测试 | — |
| **6/15** | **5 个动作齐全上线**（[MOII-405](../docs/project-management/MOII_邓晖任务清单_2026-05-13.md)）| #405 |

---

## 6. 风险与边界

| 风险 | 缓解 |
|---|---|
| 动作触发刷屏（cooldown 不够长 / 多动作同时触发）| §2.4 限制每次最多 1 动作 + cooldown 机制 + 优先级排序 |
| 动作输出跟 LLM 响应冲突（如 LLM 已说"余额够"动作又说"余额不足"）| responder 微改：动作文本**前置**到 LLM 响应前作为系统提示，让 LLM 看到再决定要不要纠正 |
| Cooldown 状态丢失（重启清空）| `action_flow_cooldown` 进 Redis（跟现有 intent_cache 同套机制）|
| 5 个动作互相依赖（如 #1 触发 #4）| §2.4 一次最多 1 动作，不形成链 |
| F6 AgentState 拆完后 action_flow 字段位置变 | §2.6 已明确放 `AgentStateMoii`（C 端 only）|

---

## 7. 不在本架构稿范围

- 具体动作 detect/execute 逻辑（每个动作单独 RFC）
- bot8p 端动作集（apps/bot8p/actions/）— 唐超 6 月规划
- 跨 app 动作触发（如 MOII 检测异常 → 通知 bot8p 店长端）— Q3 才动
- LLM 嗅探辅助（用 LLM 判断要不要触发）— 5/31 demo 不要

---

## 8. 5/14 review 时要拍板的 5 件事

| # | 决策项 | 推荐 |
|---|---|---|
| 1 | 5 个动作的具体清单 | §3 候选清单确认 |
| 2 | 5/31 demo 是否演 #1 声卡？| **不演**（桌宠未必到位），保 S3 / S4 已实现 |
| 3 | action_flow 进 5-vip 同窗口还是 5/20 后单独 PR | **5/20 后单独 PR**（避免 5-vip 太大）|
| 4 | T7 / T11 重构进 ActionDef 框架的时机 | **6/1 前** 重构 + 测试，不影响 5/31 demo |
| 5 | action_flow_cooldown 进 Redis 还是 in-memory | **Redis**（跟 intent_cache 同套）|

---

## 9. 版本

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-05-13 | v0.1 | 架构稿初版 — 节点位置 / 5 个动作候选 / ActionDef 结构 / 实现节奏 / 5 决策项。**待 5/14 邓晖 review** |
