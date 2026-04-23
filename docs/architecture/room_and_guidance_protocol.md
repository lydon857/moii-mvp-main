# Room & Guidance 协议（W4 v1）

> **状态**：W4 定稿（2026-04-22）
> **关联**：W4 任务 §A2（`docs/project-management/W4_邓晖任务规划_2026-04-20.md` L161）
> **配套**：
> - `langgraph-server/apps/moii/skills/_system/response_schema.md`（A1，3 类响应 type）
> - `voice_proxy_design.md`（W3 语音代理 + §9 LiveKit 设计）

## 0. 设计目标

W3 之前一条对话只有 `conversation_id`（= Dify session）。W4 在其上引入 **Room** 抽象，原因：

1. **Guidance 多步互动**需要服务端持续状态机驱动（FSM），不能像 W3 一样无状态短回复
2. **LiveKit 实时对话**也是房间模型（用户 + Agent 双 participant），与 guidance 共享一套抽象
3. 端侧（桌宠 / chatmoii）需要一个稳定 id 长期持有：guidance 步进的 `ack_url` 拿这个 id；LiveKit token 也按 room_id 签发

## 1. Room 抽象

### 1.1 概念

```
Conversation (Dify session)
   └─ 1:1 ─ Room (W4 新增，长期 id)
              ├─ participants: [user, agent]   ← W4 固定 2 人
              ├─ history: [...message refs]    ← 引用 conversation_messages
              ├─ guidance_state: {...} | null  ← 当前活跃 guidance session（≤1）
              └─ livekit_state: {...} | null   ← 当前活跃 LiveKit Room（≤1）
```

W4 v0 约束：**1 Room = 1 Conversation = 至多 1 个活跃 guidance_session 或 1 个活跃 LiveKit 对话**。多并发 guidance / 多参与者 LiveKit 推 W5+。

### 1.2 Room id 生成

格式：`room-<machine_no>-<conversation_id>`

- 服务端在用户首次发起对话时生成，写入 conversation_store
- 端侧从 `/v1/chat` 响应的 `room_id` 字段拿到
- 整个 conversation 生命周期内不变

### 1.3 存储

W4 不引独立 Redis FSM。Room/Guidance/LiveKit 状态全挂在 PostgreSQL `user_sessions` 表，扩字段：

```sql
ALTER TABLE user_sessions ADD COLUMN room_id           TEXT;
ALTER TABLE user_sessions ADD COLUMN participants      JSONB DEFAULT '[]'::jsonb;
ALTER TABLE user_sessions ADD COLUMN guidance_state    JSONB;  -- NULL = 无活跃 guidance
ALTER TABLE user_sessions ADD COLUMN livekit_state     JSONB;  -- NULL = 无活跃 LiveKit room
ALTER TABLE user_sessions ADD COLUMN room_updated_at   TIMESTAMPTZ;

CREATE INDEX idx_user_sessions_room_id ON user_sessions (room_id);
CREATE INDEX idx_user_sessions_room_updated_at ON user_sessions (room_updated_at);
```

`history` 不另存，复用 `conversation_messages` 表（按 session_id 关联）。

冷启动 migration：第一次启动检测到 `room_id` 列不存在 → 自动 `ALTER TABLE`；老 session `room_id` 留空，下一轮对话补写。失败可 rollback（详见 W4 §F2 user_tickets migration 同款套路）。

## 2. Guidance Session 生命周期

### 2.1 FSM 5 状态

```
                  ┌──────────┐
   首次命中 ───→  │  start   │
                  └────┬─────┘
                       │ push step 1
                       ▼
                  ┌──────────┐    ack(success)/ack(skipped)
                  │ waiting_ │ ───────────────────────────→  ┌──────────┐
                  │   user   │                                │ advancing│
                  └──┬───┬───┘                                └────┬─────┘
                     │   │ ack(failed)                             │
                     │   │ retry+1 < 2 → 同步追问                  ▼
                     │   └────── 回 waiting_user              next step?
                     │                                             │
                     │   ack(escalate) / ack(failed) retry+1 ≥ 2   │ Y → push step
                     ▼                                             │     ↑
                  ┌──────────┐                                     │ N   │
                  │escalating│ ←──────────────────────┐            │     │
                  └────┬─────┘                        └────────────┴─────┘
                       │ 写 escalate_events + 推 escalate
                       ▼
                  ┌──────────┐
                  │   ended  │ ←────────── all steps done ──────── (resolved)
                  └──────────┘
```

**retry 计数约定**：`retry_count_current_step` 从 `0` 开始，每次 `ack(failed)` 或 `ack(timeout, on_timeout=prompt_again)` 先 `+1` 再判断阈值；`+1 后 ≥ MAX_RETRY_PER_STEP (= 2)` 即转 `escalating`。
换句话说每个 step 最多 **2 次真正的用户尝试**（第 1 次 failed 时 retry→1 允许继续，第 2 次 failed 时 retry→2 触发升级），advance 或换步后 retry 归 0。

5 状态：

| 状态 | 触发 | 转出 |
|---|---|---|
| `start` | fault skill 命中 + YAML 加载成功 | push step 1 → `waiting_user` |
| `waiting_user` | 等用户 ack 或倒计时归零 | ack `success/skipped` → `advancing`；ack `failed` retry+1<2 → `waiting_user` 同步追问；ack `escalate` 或 retry+1≥2 → `escalating`；ack `timeout` 按 YAML `on_timeout`（`auto_advance` → `advancing`；`prompt_again` 与 failed 同路径走 retry） |
| `advancing` | 算下一步 | 还有下一步 → push next step → `waiting_user`；最后一步 → `ended (resolved)` |
| `escalating` | 写 `escalate_events` 表 + emit `type: escalate` 响应 | → `ended (escalated)` |
| `ended` | 终态 | 不可转出；端侧收到 `{ended: true}` 收起 UI |

> ⚠️ 实现提示：代码 `guidance_fsm.py` 把 `advancing` / `escalating` 当**概念中间态**，runtime 永远不会写入 `fsm_state="advancing"` 或 `"escalating"`（advance 直接转 `waiting_user` 或 `ended`，escalate 直接转 `ended`）。只有 `start` / `waiting_user` / `ended` 真正写入 DB。

**孤儿 GC**：扫 `guidance_state` 非空且 `room_updated_at < now() - 5min` 的 session → 自动转 `ended (abandoned)`，不写 escalate（详见 W4 §F3）。

### 2.2 `guidance_state` JSON 结构

```json
{
  "session_id": "guidance-fault-01-abc123",
  "fsm_state": "waiting_user",
  "fault_id": "fault-01",
  "current_step_id": "step-2",
  "current_step_index": 2,
  "step_total": 4,
  "tried_step_ids": ["step-1"],
  "retry_count_current_step": 0,
  "started_at": "2026-04-22T03:14:15Z",
  "last_ack_at": "2026-04-22T03:15:42Z",
  "yaml_path": "skills/fault/01_pc_no_power.yaml"
}
```

服务端每次推步 / 收 ack / 转 escalate 都更新本字段。

### 2.3 幂等

幂等键 `(room_id, step_id, attempt_id)`：

- `attempt_id` = 端侧本地生成的步内尝试 id（重发 / 网络抖动同 attempt）
- 服务端用 `(room_id, step_id, attempt_id)` 唯一约束，命中重复直接返回上次响应（不再推下一步）

## 3. `POST /v1/room/{room_id}/ack` 端点

### 3.1 Request

```http
POST /v1/room/room-PC017-1775640108/ack
Authorization: Bearer <token>
Content-Type: application/json

{
  "step_id": "step-2",
  "attempt_id": "att-9f3b2c",
  "result": "failed",
  "user_input": null,
  "metadata": {
    "client_ts": "2026-04-22T03:15:42.123Z",
    "client_version": "qt-pet-0.4.1"
  }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `step_id` | ✓ | 当前步 id（必须等于 server 推的 `current_step_id`，否则 409） |
| `attempt_id` | ✓ | 端侧生成的尝试 id；同 step 重发用同 id |
| `result` | ✓ | `success` / `failed` / `skipped` / `timeout` / `escalate` |
| `user_input` | △ | 用户在按钮外补充的文字（可空） |
| `metadata.client_ts` | △ | 端侧时间戳，用于排查时序问题 |
| `metadata.client_version` | △ | 端侧版本，便于灰度问题定位 |

### 3.2 Response — 推下一步

```json
HTTP/1.1 200 OK
{
  "room_id": "room-PC017-1775640108",
  "next": {
    "type": "guidance",
    "intent": "fault",
    "session_id": "smoke-1775640108",
    "room_id": "room-PC017-1775640108",
    "payload": { ...同 response_schema.md §3 GuidanceStep... }
  }
}
```

### 3.3 Response — guidance 终态

```json
HTTP/1.1 200 OK
{
  "room_id": "room-PC017-1775640108",
  "next": {
    "type": "guidance",
    "intent": "fault",
    "session_id": "smoke-1775640108",
    "room_id": "room-PC017-1775640108",
    "payload": {
      "session_id": "guidance-fault-01-abc123",
      "ended": true,
      "ended_reason": "resolved",
      "summary": "搞定！故障已解决"
    }
  }
}
```

### 3.4 Response — escalate

```json
HTTP/1.1 200 OK
{
  "room_id": "room-PC017-1775640108",
  "next": {
    "type": "escalate",
    "intent": "fault",
    "session_id": "smoke-1775640108",
    "room_id": "room-PC017-1775640108",
    "payload": { ...同 response_schema.md §4 escalate payload... }
  }
}
```

### 3.5 错误码

| HTTP | 场景 | body |
|---|---|---|
| 400 | 字段缺失 / `result` 非法值 | `{error: "..."}` |
| 401 | Bearer token 缺失 / 失效 | `{error: "unauthorized"}` |
| 404 | room_id 不存在 / 无活跃 guidance | `{error: "no_active_guidance"}` |
| 409 | `step_id` 与服务端不匹配（用户慢了一步 / 重发） | `{error: "step_mismatch", current_step_id: "step-3"}` |
| 429 | 同 (room_id, step_id, attempt_id) 短时高频重发 | `{error: "rate_limited"}` |

## 4. 超时 / 重试 / 升级规则表

| 触发 | 端侧动作 | 服务端动作 | FSM 转换 |
|---|---|---|---|
| 用户点 "搞定了" | POST `/ack {result: "success"}` | 算下一步 / 终态 | `waiting_user` → `advancing` → `waiting_user` 或 `ended (resolved)` |
| 用户点 "没用" | POST `/ack {result: "failed"}` | retry<2 → 重发同步追问；retry≥2 → 升级 | `waiting_user` 自循环（retry++）或 → `escalating` |
| 用户点 "跳过" | POST `/ack {result: "skipped"}` | 算下一步 | `waiting_user` → `advancing` |
| 倒计时归零（`on_timeout: auto_advance`） | POST `/ack {result: "timeout"}` | 算下一步 | 同 success |
| 倒计时归零（`on_timeout: prompt_again`） | POST `/ack {result: "timeout"}` | 推同一步 + 追问文案；retry≥2 → 升级 | `waiting_user` 重启计时 或 → `escalating` |
| 用户主动选 "转人工" | POST `/ack {result: "escalate"}` | 直接升级 | `waiting_user` → `escalating` |
| 用户超过 5min 无 ack（孤儿 GC） | 无 | 后台扫 → 自动 `ended (abandoned)` | `waiting_user` → `ended (abandoned)` |

YAML 字段 `on_timeout` 默认值 `auto_advance`（W4 v6 简化，可选字段）。

## 5. LiveKit Room URL + token 协议

> 与 guidance HTTP 链路**并存不替代**（voice_proxy_design §9.3）。LiveKit 用于持续语音对话，guidance 仍走 HTTP。

### 5.1 `POST /v1/livekit/token`

服务端用 LiveKit server-sdk 签发 join token。

#### Request
```http
POST /v1/livekit/token
Authorization: Bearer <user-token>
Content-Type: application/json

{
  "room_id": "room-PC017-1775640108",
  "participant_identity": "user-PC017",
  "participant_name": "PC017 用户"
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `room_id` | ✓ | 必须等于 conversation 已有 `room_id`；服务端在 LiveKit 侧建同名 room |
| `participant_identity` | ✓ | LiveKit 唯一 identity；W4 固定 `user-<machine_no>`，与 Agent 区分 |
| `participant_name` | △ | UI 显示名（可选） |

#### Response
```json
HTTP/1.1 200 OK
{
  "url": "wss://livekit.moii.local",
  "token": "eyJhbGciOi...",
  "room_id": "room-PC017-1775640108",
  "expires_at": "2026-04-22T05:14:15Z"
}
```

| 字段 | 说明 |
|---|---|
| `url` | LiveKit server WebSocket URL（从 `LIVEKIT_URL` 环境变量读） |
| `token` | JWT，**1h 有效**；过期重发即可 |
| `room_id` | 回显 |
| `expires_at` | token 过期时间，端侧据此提前刷新 |

### 5.2 Agent 加入

服务端启动时 LiveKit Agent worker 常驻；监听 room 创建事件，自动加入同 `room_id` 的 room（identity = `agent-moii`）。Agent 与用户通过 LiveKit 内置音轨双向流通，STT/TTS 走 W3 `providers/`（详见 W4 §J1）。

### 5.3 状态写表

`livekit_state` JSON：
```json
{
  "lk_room_name": "room-PC017-1775640108",
  "agent_identity": "agent-moii",
  "joined_at": "2026-04-22T03:20:00Z",
  "last_audio_at": "2026-04-22T03:25:33Z"
}
```

孤儿 GC：`livekit_state.last_audio_at < now() - 10min` → 服务端通知 Agent 离开 room + 清字段（详见 W4 §F3）。

## 6. Migration（W3 → W4）

| 项 | W3 | W4 v0 |
|---|---|---|
| Conversation id | Dify `conversation_id` | 不变 |
| Room id | 不存在 | 服务端首次 `/v1/chat` 时生成 `room-<machine_no>-<conv_id>`，端侧持久化 |
| 单端点 ack | 不存在 | `POST /v1/room/{id}/ack`（单次往返推下一步） |
| FSM 状态 | 无服务端状态 | `user_sessions.guidance_state` JSON |
| LiveKit | 不存在 | `POST /v1/livekit/token` 签发 join token + Agent worker 自动加入 |

## 7. action_script（W5+ 占位）

W4 显式**不**做 OS 自动操作整块（`action_script` 类型 / `/v1/script_result` 端点 / ActionRunner / 整包前总确认 modal）。预留接口位：

- 协议层：`response_schema.md` 未来加 `type: "action_script"`，payload 含 `steps[].action_id`
- 端点位：`POST /v1/room/{id}/script_result` —— 与 `/ack` 平行
- YAML 字段：`execution_mode: auto | mixed` —— 当前所有故障 W4 强制 `guided`

W5+ 回归时：YAML `on_failed` 字段强制必填、整包前 modal 桌宠 UI、OS 白名单（详见 W3 voice_proxy_design §9.5 暂缓项）。

## 8. Open questions（W5+）

- 多并发 guidance（同一 conversation 同时跑 2+ FSM）— 暂缓
- 多 LiveKit 参与者（人 + Agent + 第二个人 / 录制 bot）— 暂缓
- WebSocket / SSE 推送替代 ack 短轮询 — 暂缓（端侧本地倒计时驱动 HTTP 即可）
- `participants` 字段引入第三方人设（如店长 Agent 串入） — W5+
