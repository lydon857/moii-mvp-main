# 桌宠 LiveKit 接入指南（实时对话）

> **受众**：桌宠客户端开发（QT / Electron / Tauri），何建峰 issue #42
> **范围**：LiveKit 长连接 / 实时双工对话路径；HTTP 按住说话路径见 `desktop_pet_voice.md`
> **服务端**：langgraph-server H0 token 端点 + J1 Agent worker
> **作者**：邓晖  **2026-04-27**

---

## 〇、什么时候用 LiveKit、什么时候用 HTTP

桌宠有两条语音路径，并存不替代：

| 场景 | 路径 | 触发 | 双工 | 延迟感受 |
|---|---|---|---|---|
| **按一下说一句** | HTTP（`desktop_pet_voice.md`） | 用户点麦 → 录 → 上传 → 等回 | 否 | 1-3s |
| **常驻聊天 / 边听边说** | LiveKit | 进对话页 = 加 room | 是（barge-in） | <500ms |

服务端 `LIVEKIT_ENABLED=false` 时 token 端点返回 503，桌宠**必须自动降级到 HTTP 路径**。这是部署没装好 LiveKit 凭证时的兜底，不是临时态。

---

## 一、整体流程图

```
┌──────────────┐         ① POST /v1/livekit/token
│  桌宠对话页   │  ─────────────────────────────────►  langgraph-server
│  (LiveKit ON) │                                        │
└──────┬───────┘  ◄───────────────────────────────────  │
       │            { url, token, room, identity, expires_at }
       │
       │ ② new Room().connect(url, token)
       ▼
  ┌──────────────────┐         WebRTC（音频流双向）
  │  LiveKit SFU     │  ◄────────────────────────────►  Agent Worker
  │  (livekit-server)│         (livekit-agents 进程)    │ ↕ langgraph
  └──────────────────┘                                  │   (skill 链路)
       ▲
       │ ③ DataChannel: {"type":"agent_state","new":"speaking"}
       │ ④ Audio Track (Agent TTS) → 桌宠扬声器
       │ ⑤ Audio Track (Mic)        ← 桌宠麦
       │
  对话气泡 + 5 色灯 + 双工打断
```

> SFU = LiveKit 服务器；Agent Worker = `apps/moii/services/voice/livekit_agent.py` 起的常驻进程。
> 客户端**不直连 langgraph-server 的 STT/TTS HTTP**，所有音频都走 SFU 转给 Agent。

---

## 二、SDK 选型（按桌宠技术栈）

| 桌宠技术栈 | SDK | 包名 / 仓库 |
|---|---|---|
| **Electron / Tauri** | `livekit-client`（官方 JS） | `npm i livekit-client` |
| **Qt (C++)** | `livekit-rtc-cpp` 官方实验性，**或** WebView 套 livekit-client | github.com/livekit/client-sdk-cpp |
| **纯 Web** | `livekit-client` |  |
| **Python（仅测试 / 探针）** | `livekit-rtc` | `pip install livekit livekit-api` |

> Qt 这条线官方 C++ SDK 还在 alpha，现实方案：先 Electron 套壳 / WebView2 嵌 livekit-client，等 C++ SDK 成熟。

---

## 三、三步对接

### 3.1 拿 token

```http
POST /v1/livekit/token
Authorization: Bearer <LANGGRAPH_API_TOKEN>
Content-Type: application/json

{
  "site_id": "store-1",
  "machine_no": "PC017"
}
```

**响应 200**：

```json
{
  "url":        "ws://livekit.example.com:7880",
  "token":      "<JWT>",
  "room":       "moii-store-1-PC017",
  "identity":   "store-1-PC017-abc12345",
  "expires_at": 1714201234
}
```

**关键约束**：
- `room` **不接受客户端覆盖**，服务端按 `site_id + machine_no` 生成（多店隔离硬约束）。请求里塞 `room` 字段会被 422 拒。
- 部署如果配了 `UPSTREAM_AUTH_USERNAME`，请求 `site_id` 必须一致；不一致 400 + 拒签发。
- `expires_at` 是绝对秒，默认 TTL = 1 小时（`LIVEKIT_TOKEN_TTL_SEC`）。**临过期前 5 分钟主动重签**，不要等 SFU 踢人。

**降级码**：

| 状态 | 含义 | 桌宠行为 |
|---|---|---|
| 503 | `LIVEKIT_ENABLED=false` | 切 HTTP 路径，UI 标"普通模式" |
| 500 | 服务端缺凭证 / SDK / 签发异常 | 切 HTTP 路径 + 上报埋点 |
| 400 | site_id 不匹配 / 缺字段 | 检查桌宠配置；不重试 |

### 3.2 加 room（Electron / livekit-client 样例）

```js
import { Room, RoomEvent } from 'livekit-client'

const { url, token } = await fetch('/v1/livekit/token', {
  method: 'POST',
  headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' },
  body: JSON.stringify({ site_id, machine_no }),
}).then(r => r.json())

const room = new Room({
  adaptiveStream: true,
  dynacast: true,
  audioCaptureDefaults: {
    sampleRate: 16000,        // 与 Agent 的 silero VAD / Whisper 期望一致
    channelCount: 1,
    echoCancellation: true,
    noiseSuppression: true,
  },
})

await room.connect(url, token)
await room.localParticipant.setMicrophoneEnabled(true)   // 推麦
```

### 3.3 收 Agent 状态 + 收音

```js
// ① Agent 状态机镜像（5 色灯）
room.on(RoomEvent.DataReceived, (payload, participant) => {
  const msg = JSON.parse(new TextDecoder().decode(payload))
  if (msg.type === 'agent_state') {
    setLight(msg.new)   // idle:灰 / listening:绿 / thinking:黄 / speaking:蓝 / interrupted:红
  }
})

// ② Agent 的 TTS 音轨自动订阅（连接时已开 auto_subscribe=AUDIO_ONLY）
room.on(RoomEvent.TrackSubscribed, (track, pub, participant) => {
  if (track.kind === 'audio') {
    track.attach(audioElement)   // <audio> 元素自动播
  }
})

// ③ 错误兜底
room.on(RoomEvent.Disconnected, (reason) => {
  showBanner('实时对话已断开')
  // J1 Agent 与 room/participant 同生同死，不会主动 idle disconnect；
  // 收到 Disconnected 一律按异常处理（网络断、对端关、Agent crash）→ 走重连
})
```

---

## 四、5 色灯（Agent 状态机）

Agent 把内部状态通过 DataChannel 推给桌宠，UI 据此亮灯：

| 状态 | 色 | 含义 | 用户感知 |
|---|---|---|---|
| `idle` | 灰 | 空闲 | "无人对话" |
| `listening` | 绿 | 你说话被收到 | "在听" |
| `thinking` | 黄 | LLM 处理中 | "在想" |
| `speaking` | 蓝 | TTS 播放中 | "在答" |
| `interrupted` | 红（瞬态） | 你在 TTS 期间又开口 | "已打断" |

非法转移服务端只 `warn` 不抛，桌宠收到 `interrupted` 后下一帧大概率回 `listening`。**不要 hard-block UI**。

DataChannel payload schema：

```json
{ "type": "agent_state", "new": "speaking" }
```

> J1 实现只发 `new`，**没有 `old` 字段**（避免与客户端镜像状态机不一致时给错误的 transition 信号）。
> 客户端只需根据 `new` 更新 5 色灯，不要拿 `msg.old` 做任何分支逻辑（拿到必 undefined）。

未来如果加新事件类型（例如 `tts_chunk` / `escalate`），仍走 `type` 区分。**桌宠收到不认识的 `type` 必须忽略，不要 throw**。

---

## 五、双工打断 UX

LiveKit Agent 配置了 `allow_interruptions=True`（硬规则 #5），用户在 Agent 说话时开口，Agent 立刻：

1. 停 TTS（音轨变静）
2. 状态机切 `speaking → interrupted → listening`
3. 重新走 STT → LLM 流程

**桌宠 UI 的事**：
- 用户开口时**不要主动停 TTS** — Agent 自己会停。客户端一停反而和 SFU 抢，出现重复打断。
- 收到 `interrupted` 状态可以加个 0.3s 的红光闪烁动画，让用户感知"打断生效"。
- 麦克风按钮在整个 LiveKit session 期间**保持常亮**；不要做"按下/松开"逻辑（那是 HTTP 路径的事）。

---

## 六、和 HTTP 路径的边界

| 行为 | LiveKit 路径 | HTTP 路径 |
|---|---|---|
| 唤醒词 | 端侧（Porcupine / OpenWakeWord），唤醒后才连 room | 端侧，唤醒后点麦 |
| `paper_id` / 用户绑定 | **H0 当前仅绑定 `site_id + machine_no`**（`api_livekit.py` 签 token 只 `.with_identity()` / `.with_name()` / grants，**不写 metadata、不含 `paper_id`**）；后续如需用户绑定，需扩展 `TokenRequest` + `.with_metadata()` | request body 传 |
| `conversation_id` | 一个 room session = 一个 conv，由 Agent 内部生成（`lk-<room>-<uuid>`） | 客户端自己生成 |
| Skill 链路 | Agent 内部 `chat_once` 走完整 langgraph（dispatcher / router / FAQ / billing / menu）| `/v1/chat-messages` 同 |
| 长时间无声 | Agent 与 room/participant 同生同死，**不主动 idle disconnect**；要散场客户端自己 `room.disconnect()` | 不适用（一问一答） |

> **不要在 LiveKit session 中 fallback 调 `/v1/audio/*` HTTP 端点**。
> Agent 已经在房里跑，HTTP 端点和 LiveKit 是平行的两条路径，混着用会双倍计费 + 时序错乱。
> 真要降级，整体切回 HTTP 路径并 disconnect room。

---

## 七、错误处理 / 重连

| 现象 | 原因 | 处理 |
|---|---|---|
| `connect()` 直接 throw | URL / token 格式错或网络不通 | toast "实时对话连接失败"，切 HTTP 模式 |
| 中途被 disconnect | 网络波动 / Agent worker crash / SFU 重启（J1 **不会** idle 主动断） | 一律按异常处理，走重连或切 HTTP 模式 |
| `agent_state` 卡在 `thinking` >10s | LLM 慢 / skill 卡住 | UI 转圈即可，不要主动断 |
| token 临过期 | 默认 TTL=1h | 临 5min 重 POST `/v1/livekit/token` 拿新 token，**当前 room 不掉**，updateToken 即可 |
| 切前后台 | OS 暂停麦权限 | `room.disconnect()`，回前台再走 3.1 |

---

## 八、配置项（部署侧，给何建峰对账用）

服务端 `.env`：

| 变量 | 默认 | 说明 |
|---|---|---|
| `LIVEKIT_ENABLED` | `false` | false 时 token 端点 503 |
| `LIVEKIT_URL` | `ws://livekit:7880` | 桌宠拿到的连接地址 |
| `LIVEKIT_API_KEY` / `_SECRET` | — | 服务端签 JWT 用，桌宠看不到 |
| `LIVEKIT_TOKEN_TTL_SEC` | `3600` | token 有效期 |
| `LIVEKIT_DEFAULT_ROOM_PREFIX` | `moii` | room 名前缀 |

公网部署时 `LIVEKIT_RTC_USE_EXTERNAL_IP=true`，路由器/安全组开 `7882/udp`（媒体流）。

---

## 九、联系人 / 配套文档

- 服务端：邓晖
- 设计：`docs/architecture/voice_proxy_design.md`（§9 LiveKit 模型）
- HTTP 兜底路径：`docs/api-design/desktop_pet_voice.md`
- 桌宠窗口/动画/生命周期：何建峰 issue #42
