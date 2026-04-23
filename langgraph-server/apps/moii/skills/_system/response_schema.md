# MOII 响应协议（W4 v1）

> **状态**：W4 定稿（2026-04-22）  
> **关联**：W4 任务 §A1（`docs/project-management/W4_邓晖任务规划_2026-04-20.md` L160）  
> **配套**：`room_and_guidance_protocol.md`（A2，Room/Session 生命周期 + `/v1/room/{id}/ack` 端点）

## 0. 设计目标

W3 的响应只是一个字符串 `response: "..."`。W4 引入 3 种**显式类型**，让端侧（桌宠 / Web）能区分"单段回复"、"多步互动"、"已升级"三类，从而走不同的 UI 通路。

- **`text`** — 兜底类型；单段文字回复，无后续动作（W3 行为）
- **`guidance`** — 多步用户互动（如故障引导）；端侧渲染步骤气泡 + 倒计时 + 按钮，每步通过 `/v1/room/{id}/ack` 推进
- **`escalate`** — 升级事件；写入 `escalate_events` 表，端侧只显示一段 "已转人工" 文案，**W4 不推外部通道**（QQ/企微/邮件 W5+）

W4 显式**不**做的类型：`action_script`（OS 自动操作整块下沉 W5+）。

## 1. 通用包装

所有响应统一包在 LangGraph 节点输出的 `response` 字段；端侧拿到的 JSON 形如：

```json
{
  "type": "text" | "guidance" | "escalate",
  "intent": "billing|fault|food|game|faq|chitchat|...",
  "session_id": "<conversation_id>",
  "room_id": "<room_id>",
  "payload": { ... 各 type 自定义 ... }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `type` | ✓ | 三选一：`text` / `guidance` / `escalate` |
| `intent` | ✓ | 路由命中的意图（用于端侧埋点） |
| `session_id` | ✓ | 会话 id（= Dify `conversation_id`） |
| `room_id` | △ | `guidance` 和 `escalate` 必填（与 `/v1/room/{id}/ack` 对应）；`text` 可省 |
| `payload` | ✓ | 类型特定字段，见下 |

## 2. `type: "text"`

### 用途
- 兜底类型，所有非 guidance / 非 escalate 的回复都走这个
- W3 的 `{response: "..."}` 等价于 `{type: "text", payload: {text: "..."}}`

### Payload schema
```json
{
  "type": "text",
  "intent": "billing",
  "session_id": "smoke-1775640108",
  "payload": {
    "text": "你的余额还有 28.50 元，差不多够用 1 小时。",
    "voice_text": "余额二十八点五，还能玩一小时左右。"
  }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `text` | ✓ | 屏幕展示文字（无长度硬限） |
| `voice_text` | △ | TTS 播报版（已压到 ≤`VOICE_REPLY_MAX_CHARS=80` 字）；不填则端侧自降级用 `text` |

### 端侧行为
聊天气泡渲染 `text`；语音入口播 `voice_text || text`。

## 3. `type: "guidance"`

### 用途
- 故障引导（W4 所有 fault skill 走这条）
- 服务端起 guidance session → FSM 推第一步 → 端侧渲染 → 用户点 ack → POST `/v1/room/{id}/ack` → 服务端推下一步 / end / escalate

### Payload schema
```json
{
  "type": "guidance",
  "intent": "fault",
  "session_id": "smoke-1775640108",
  "room_id": "room-PC017-1775640108",
  "payload": {
    "session_id": "guidance-fault-01-abc123",
    "fault_id": "fault-01",
    "step_id": "step-2",
    "step_index": 2,
    "step_total": 4,
    "instruction": "试着按一下显示器后面的电源键，看看灯亮不亮。",
    "voice_instruction": "按一下显示器电源键，看灯亮没。",
    "buttons": [
      {"id": "ok", "label": "搞定了", "result": "success"},
      {"id": "no", "label": "没用", "result": "failed"},
      {"id": "skip", "label": "跳过", "result": "skipped"}
    ],
    "timeout_sec": 30,
    "on_timeout": "auto_advance",
    "ack_url": "/v1/room/room-PC017-1775640108/ack"
  }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `session_id` | ✓ | guidance session id（与 conversation `session_id` 不同 — 这是 FSM 的 id） |
| `fault_id` | ✓ | 命中的故障 id（对应 `skills/fault/*.yaml` 的 `id`） |
| `step_id` | ✓ | 当前步 id（YAML 里的 `steps[].id`） |
| `step_index` | ✓ | 当前步序号（1-based，给 UI 显示 "2 / 4"） |
| `step_total` | ✓ | 步骤总数 |
| `instruction` | ✓ | 屏幕展示文字（无长度硬限） |
| `voice_instruction` | △ | TTS 播报版（≤80 字硬限，**`step.instruction ≤ VOICE_REPLY_MAX_CHARS=80`**）；不填则端侧自降级用 `instruction` |
| `buttons` | ✓ | 用户可选按钮，至少 1 个；`result` ∈ `{success, failed, skipped, timeout, escalate}` |
| `timeout_sec` | ✓ | 端侧倒计时秒数（默认 30） |
| `on_timeout` | ✓ | `auto_advance`（自动 ack timeout）/ `prompt_again`（追问后重启计时）；FSM 来源于 YAML `on_timeout` 字段 |
| `ack_url` | ✓ | POST `/v1/room/{id}/ack` 完整路径 |

### Guidance 终态响应

FSM 进入 `ended` 状态后，服务端推送一个**终态响应**（也走 `type: guidance`，但 `payload` 简化）：

```json
{
  "type": "guidance",
  "intent": "fault",
  "session_id": "smoke-1775640108",
  "room_id": "room-PC017-1775640108",
  "payload": {
    "session_id": "guidance-fault-01-abc123",
    "ended": true,
    "ended_reason": "resolved" | "escalated" | "abandoned",
    "summary": "故障已解决，重启显示器搞定。"
  }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `ended` | ✓ | 终态固定 `true` |
| `ended_reason` | ✓ | `resolved` / `escalated`（已转 escalate）/ `abandoned`（用户超时离开 GC） |
| `summary` | △ | 屏幕展示总结一句话；`escalated` 时引导用户去看升级响应 |

### 端侧行为
- 收到 `guidance` 步响应 → 渲染气泡 + 按钮 + 启动 `timeout_sec` 倒计时
- 用户点按钮 / 倒计时归零 → POST `ack_url` body `{step_id, attempt_id, result}` → 等下一步响应
- 收到 `ended: true` → 收起 guidance UI，按 `summary` 展示一段话；若 `ended_reason: escalated`，下一条响应应是 `type: escalate`

## 4. `type: "escalate"`

### 用途
- guidance 走完所有步仍未解决 / 用户主动选 escalate / FSM 强制升级
- 服务端写 `escalate_events` 表（见 W4 §E1） + 推一段"已转人工"文字给端
- **W4 不推外部通道**（QQ / 企微 / 邮件 W5+）；管理后台拉表展示为准

### Payload schema
```json
{
  "type": "escalate",
  "intent": "fault",
  "session_id": "smoke-1775640108",
  "room_id": "room-PC017-1775640108",
  "payload": {
    "escalate_event_id": 4217,
    "fault_id": "fault-01",
    "machine_no": "PC017",
    "summary": "我已经把这事记下了，工作人员会在 10 分钟内过来看。",
    "voice_summary": "我已记录，工作人员会过来。",
    "tried_step_ids": ["step-1", "step-2", "step-3"],
    "duration_sec": 187,
    "suggested_action": "现场检查电源线 / 显示器排线"
  }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `escalate_event_id` | ✓ | `escalate_events` 表行 id；管理后台跳详情用 |
| `fault_id` | ✓ | 命中的故障 id |
| `machine_no` | ✓ | 机器号；从 conversation context 抽出 |
| `summary` | ✓ | 屏幕展示文字（用户看到的"已转人工"那句话） |
| `voice_summary` | △ | TTS 播报版（≤80 字硬限） |
| `tried_step_ids` | ✓ | 升级前已尝试的步 id 列表（FSM 走过的轨迹） |
| `duration_sec` | ✓ | 从起 guidance 到 escalate 的耗时（秒） |
| `suggested_action` | △ | 给现场人员的建议动作；YAML `escalate.suggested_action` 字段 |

### 端侧行为
渲染 `summary` 气泡（带"已转人工"标记），收起 guidance UI；不再期待用户输入。

## 5. 长度硬限：`VOICE_REPLY_MAX_CHARS`

| 类型 | 字段 | 硬限 |
|---|---|---|
| `text` | `voice_text` | ≤80 字（`VOICE_REPLY_MAX_CHARS`，`config.py` L119） |
| `guidance` | `voice_instruction` | ≤80 字 |
| `escalate` | `voice_summary` | ≤80 字 |

服务端在 emit 前**强制裁剪**（不返回错误），裁剪策略：按句号 / 逗号截断到 ≤80 字，最后实在没标点就硬切 + "..." 结尾。

> 端侧渲染文字（`text` / `instruction` / `summary`）**无长度限制**。语音字段的硬限是为了 TTS 不超过 ~5 秒播放、避免用户被长段语音劝退。

## 6. Migration（W3 → W4）

W3 现有节点输出仍是 `{response: "...", last_intent: "..."}`；W4 兼容方案：

1. **engine/aggregator.py / responder.py**（短期兼容层）：
   - 输出仍是 `response` 字段，但**包成新 schema**：`{response: {type: "text", payload: {text: answer}}}`
   - `last_intent` / `messages` 字段保持不变
2. **fault skill / guidance FSM**（W4 §C2）：直接输出 `{type: "guidance", ...}`
3. **escalate FSM 出口**（W4 §E1）：直接输出 `{type: "escalate", ...}`
4. **端侧（桌宠 / chatmoii）**：W4 升级一次，按 `response.type` 分支渲染；不识别的 type 兜底走 `text`

## 7. JSON Schema（机器可校验）

为简明，W4 不强制写 OpenAPI YAML；端侧 / 服务端共享下面的 TypeScript 类型即可（详见 `chatmoii` 客户端 PR）：

```ts
type MoiiResponse =
  | { type: "text"; intent: string; session_id: string; room_id?: string;
      payload: { text: string; voice_text?: string } }
  | { type: "guidance"; intent: string; session_id: string; room_id: string;
      payload: GuidanceStep | GuidanceEnd }
  | { type: "escalate"; intent: string; session_id: string; room_id: string;
      payload: { escalate_event_id: number; fault_id: string; machine_no: string;
                 summary: string; voice_summary?: string;
                 tried_step_ids: string[]; duration_sec: number;
                 suggested_action?: string } };

type GuidanceStep = {
  session_id: string; fault_id: string; step_id: string;
  step_index: number; step_total: number;
  instruction: string; voice_instruction?: string;
  buttons: { id: string; label: string; result: "success"|"failed"|"skipped"|"timeout"|"escalate" }[];
  timeout_sec: number;
  on_timeout: "auto_advance" | "prompt_again";
  ack_url: string;
};

type GuidanceEnd = {
  session_id: string;
  fault_id?: string;    // 命中 fault 时必带，对齐 GuidanceStep
  ended: true;
  ended_reason: "resolved" | "escalated" | "abandoned";
  summary?: string;
};
```

## 8. Open questions（W5+）

- `action_script` 类型回归（OS 自动操作整块）— 设计已暂缓 W5+
- `mixed` execution_mode（部分 auto + 部分 guided）— 暂缓 W5+
- 多 LiveKit 参与者场景下的响应广播策略 — 暂缓 W5+
