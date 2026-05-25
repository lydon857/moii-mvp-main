# 桌宠语音交互 — 验收说明文档

> **项目**：8claw-mvp / desktop-pet + chatmoii  
> **作者**：何建峰  
> **日期**：2026-05-25  
> **技术栈**：Qt 6 (C++ / QWebEngine) + Vue 3 (Vite / Composables)

---

## 一、架构概览

```
┌──────────────────────────────────────────────────────────┐
│                     Qt 桌宠 (PetWidget)                   │
│  ┌──────────┐   QWebChannel    ┌──────────────────────┐  │
│  │ KwsWorker │ ←──信号/槽───→  │ ChatBridge (JS↔C++)  │  │
│  │ (sherpa-  │                 └──────────────────────┘  │
│  │  onnx ASR)│                          ↕                │
│  └──────────┘               Vue WebEngine (chatmoii)     │
│       ↑                    ┌─────────────────────────┐   │
│    麦克风                   │ useLightState (5灯状态机) │   │
│    (16kHz PCM)             │ useVoiceWs   (WS+HTTP)  │   │
│                            │ MoiiChatView (UI主组件)  │   │
│                            └─────────────────────────┘   │
│                                      ↕                   │
│                        langgraph-server v8 (后端)         │
│                        WS: /v1/voice/stream              │
│                        HTTP: /v1/chat-messages            │
└──────────────────────────────────────────────────────────┘
```

**信号流向**：

- **唤醒**：麦克风 → KwsWorker(sherpa-onnx) → `keywordDetected` 信号 → PetWidget 打开 chatWeb → Vue 收到 `wakeUp` 事件
- **用户说话**：KwsWorker → `speechStarted` / `asrTextReady` 信号 → PetWidget → QWebChannel `pushToJS` → Vue `asrState` 变化
- **AI 回复**：Vue → WS/HTTP → 后端 → `agentText` / `agentAudio` → Vue 播放 TTS
- **灯光同步**：Vue `lightState` 计算属性变化 → `sendDataToQt({type:7})` → PetWidget 切换光圈颜色 + logo 帧集

---

## 二、验收项

### AC-1：桌宠主图标 5 色灯切换可见

**需求**：5 个色彩态（灰/蓝/黄/绿/红）都能正确切换，桌宠光圈 + logo 图片同步变色。

#### 2.1 五灯状态机 (`useLightState.js`)

```javascript
export const lightState = computed(() => {
  if (asrState.value === 'recording') return 'blue'       // 用户说话中（最高优先级）
  if (agentState.value === 'thinking') return 'yellow'     // agent 思考中
  if (agentState.value === 'speaking' || ttsPlaying.value) return 'green'  // TTS 播放中
  if (hasServerError.value || (wsState.value === 'disconnected' && !httpFallback.value)) return 'red'
  return 'grey'                                            // 空闲
})
```

**状态来源与触发条件**：

| 颜色 | 状态变量 | 触发时机 | 清除时机 |
|------|---------|---------|---------|
| 灰 grey | 默认 | 无其他状态激活 | — |
| 蓝 blue | `asrState = 'recording'` | KwsWorker 检测到用户开始说话（`speechStarted` 信号） | ASR 一句话结束（`asrText` 事件），`asrState = 'idle'` |
| 黄 yellow | `agentState = 'thinking'` | 后端 WS 推送 `agent_state: thinking`；HTTP 模式下 `sendUserTextHttp` 主动设置 | 后端推送下一个状态；HTTP 模式请求完成 |
| 绿 green | `agentState = 'speaking'` 或 `ttsPlaying = true` | 后端推送 `agent_state: speaking`；本地 Audio 开始播放时设 `ttsPlaying = true` | 本地 Audio `onended` 时设 `ttsPlaying = false` |
| 红 red | `hasServerError = true` 或 `wsState = 'disconnected'`（且未 HTTP 降级） | WS 错误事件；WS 断开且重连中 | WS 重新连上自动清除 |

**关键设计**：
- `ttsPlaying` 解决了"服务端 speaking 状态结束但本地 TTS 仍在播放"导致绿灯提前消失的问题
- HTTP 降级模式下 WS 断开不显示红灯（`httpFallback.value` 为 true 时跳过红灯判断）

#### 2.2 Qt 端光圈 + logo 切换 (`petwidget.cpp`)

```cpp
// lightStateChanged 信号 → 切换帧集 + 触发重绘
connect(m_chat->bridge(), &ChatBridge::lightStateChanged, this, [this](const QString &state) {
    m_lightState = state;
    const QPixmap *src = m_framesGrey;
    if (state == QLatin1String("blue"))        src = m_framesBlue;
    else if (state == QLatin1String("yellow")) src = m_framesYellow;
    else if (state == QLatin1String("green"))  src = m_framesGreen;
    else if (state == QLatin1String("red"))    src = m_framesRed;
    std::copy(src, src + 6, std::begin(m_frames));
    update();  // 触发 paintEvent 重绘光圈
});
```

- 每个颜色对应 6 帧预生成的 logo 精灵图（`resources/sprites/{blue,grey,yellow,green,red}/`）
- `paintEvent` 中根据 `m_lightState` 设置光圈渐变色（外环/中环/核心三层），带呼吸动画

#### 2.3 演示路径

| 步骤 | 操作 | 预期灯色 |
|------|------|---------|
| 1 | 桌宠空闲 | 灰 |
| 2 | 说"你好小墨"唤醒 | 灰 → 黄（发送唤醒文本到后端） |
| 3 | 后端开始回复 | 黄 → 绿（TTS 播放中） |
| 4 | TTS 播放完毕 | 绿 → 灰 |
| 5 | 用户继续说话 | 灰 → 蓝（KWS 检测到语音） |
| 6 | 一句话说完 | 蓝 → 黄（发送到后端） |
| 7 | 断开后端 | 灰 → 红（WS 断开） |

---

### AC-2：Barge-in（语音打断）

**需求**：TTS 播放中（绿灯），用户说话打断 → 当前 TTS 立即停止 + 发送新请求。

#### 2.4 打断流程

```
用户说话 (TTS 播放中)
    ↓
KwsWorker 检测到语音 → speechStarted 信号
    ↓  
蓝灯亮起 (asrState = 'recording')
    ↓
KwsWorker 识别完成 → asrTextReady("点份小面")
    ↓
MoiiChatView asrText 处理:
    1. asrState = 'idle'              // 蓝灯灭
    2. stopAllAudio(false)            // 停止 TTS，不发 resumeKws
    3. ttsPlaying = false             // 绿灯灭
    4. sendQuery("点份小面")          // 发新请求 → 黄灯
```

#### 2.5 核心代码 (`MoiiChatView.vue` — asrText 处理)

```javascript
} else if (event === 'asrText') {
  if (voiceMode.value === 1) {
    asrState.value = 'idle'  // 蓝灯灭
  }
  if (voiceMode.value === 1 && text.trim()) {
    cancelAutoClose()
    // TTS 正在播放 → 打断：停 TTS 但不 resumeKws（马上发新请求）
    if (currentAudioEl) {
      stopAllAudio(false)
      ttsPlaying.value = false
    }
    sendQuery(text.trim())
  }
}
```

#### 2.6 sendQuery 中的打断处理

```javascript
// 如果 agent 正在 speaking 或本地仍有音频 → 先打断
if (agentState.value === 'speaking' || currentAudioEl) {
  stopAllAudio(false)          // 停播，不发 resumeKws
  ttsPlaying.value = false     // 清绿灯
  if (agentState.value === 'speaking') voiceWs.interrupt()  // WS 发 interrupt 信号
}
```

#### 2.7 stopAllAudio 防副作用

```javascript
function stopAllAudio(doResumeKws = true) {
  if (currentAudioEl) {
    // 先移除事件监听，防止 src='' 触发 onerror 里的 resumeKws
    currentAudioEl.onended = null
    currentAudioEl.onerror = null
    try { currentAudioEl.pause() } catch {}
    currentAudioEl.src = ''
    currentAudioEl = null
  }
  if (doResumeKws) {
    ttsPlaying.value = false
    resumeKws()
  }
}
```

**关键点**：`stopAllAudio(false)` 在打断场景下不发 `resumeKws()`，避免触发 6s 对话超时关闭 chatWeb。同时先清除 `onended/onerror` 监听器，防止 `src = ''` 触发残留回调。

#### 2.8 TTS 播放期间对话超时保护 (`petwidget.cpp`)

```cpp
// AEC 模式下：pause=true（TTS 开始播放）→ 暂停对话超时
// pause=false（TTS 播完）→ 重启 6s 对话超时
if (m_aecEnabled && m_voiceMode == 1) {
    if (!pause) {
        QMetaObject::invokeMethod(m_kwsWorker, "startDialogue",
                                  Qt::QueuedConnection, Q_ARG(bool, true));  // 6s 超时
    } else {
        QMetaObject::invokeMethod(m_kwsWorker, "startDialogue",
                                  Qt::QueuedConnection, Q_ARG(bool, false)); // 无超时
    }
    return;
}
```

**解决的问题**：长 TTS 回复（200+ 字）多段音频播放时，段间不会误触 6s 超时关闭 chatWeb。

---

### AC-3：WS 失败 HTTP 降级

**需求**：WS 断开 → 3 次指数退避重连失败 → 自动 fallback 到 `/v1/chat-messages` HTTP（纯文字，无 TTS）→ 5 灯变红提示。

#### 2.9 重连策略 (`useVoiceWs.js`)

```javascript
const MAX_RECONNECT = 3          // 最多重连次数
const BASE_BACKOFF_MS = 2000     // 初始退避 2s
const MAX_BACKOFF_MS = 30000     // 最大退避 30s
```

**重连时序**：

```
WS 断开
  → 2s 后第 1 次重连
  → 失败 → 4s 后第 2 次重连
  → 失败 → 8s 后第 3 次重连
  → 失败 → httpFallback = true，触发 'ws_fallback_http' 事件
           UI 提示："语音连接失败，已切换到文字模式"（显示 5 秒）
```

**不重连的场景**：
- 用户主动关闭（`closedByUser = true`）
- 正常关闭（`ev.code === 1000`）
- 鉴权失败（`ev.code === 1008`）

#### 2.10 ws.onclose 重连逻辑

```javascript
ws.onclose = (ev) => {
  wsState.value = 'disconnected'
  stopPing()
  if (closedByUser || ev.code === 1008 || ev.code === 1000) return

  reconnectCount++
  if (reconnectCount > MAX_RECONNECT) {
    // 超限 → 降级 HTTP
    httpFallback.value = true
    fire('error', 'ws_fallback_http')
    return
  }
  // 指数退避
  const delay = Math.min(BASE_BACKOFF_MS * Math.pow(2, reconnectCount - 1), MAX_BACKOFF_MS)
  reconnectTimer = setTimeout(() => connect(), delay)
}
```

#### 2.11 HTTP 降级请求 (`sendUserTextHttp`)

```javascript
async function sendUserTextHttp(text) {
  // 模拟 WS thinking 状态 → 黄灯
  agentState.value = 'thinking'
  fire('stateChange', 'thinking')

  const res = await fetch(`${baseUrl}/v1/chat-messages`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${cfg.apiToken}`,
    },
    body: JSON.stringify({
      query: text,
      inputs: { paper_id: machineNo, site_id: cfg.siteId, input_modality: 'voice' },
      conversation_id: httpConversationId || '',
      response_mode: 'blocking',
      user: machineNo,
    }),
  })

  const data = await res.json()
  // 模拟 WS 事件流 → UI 无需区分来源
  fire('agentText', data.answer)
  agentState.value = 'listening'
  fire('agentDone')
}
```

**HTTP 降级特点**：
- 纯文字交互，无 TTS 音频
- `conversation_id` 跨轮保持（多轮对话记忆不丢）
- 通过 `fire()` 触发与 WS 相同的事件，UI 层 `MoiiChatView` 无需区分来源
- 请求失败时触发 `chat_failed` 错误，气泡显示 "我没听清，再说一遍呗"

#### 2.12 sendQuery 降级路由

```javascript
// 通过 WS 或 HTTP 降级发送文本
if (wsState.value === 'connected') {
  voiceWs.sendUserText(query)            // WS 正常
} else if (httpFallback.value) {
  voiceWs.sendUserTextHttp(query)        // HTTP 降级
} else {
  // WS 断开且仍在重连中 → 提示用户
  pendingAssistantMsg.content = '后端未连接，请检查网络'
  pendingAssistantMsg.error = true
}
```

#### 2.13 灯光行为

| WS 状态 | httpFallback | 灯色 | 说明 |
|---------|-------------|------|------|
| connected | false | 正常五灯 | WS 正常工作 |
| disconnected | false | 红 | WS 断开，重连中 |
| disconnected | true | 灰（非红） | HTTP 降级模式，可正常交互 |

#### 2.14 手动重连 (`retryConnect`)

```javascript
function retryConnect() {
  reconnectCount = 0
  httpFallback.value = false
  // 清理旧连接，重新连 WS
  connect()
}
```

WS 重连成功后自动恢复：`reconnectCount = 0`，`httpFallback = false`，`hasServerError = false`。

---

## 三、文件清单

| 文件 | 职责 |
|------|------|
| `chatmoii/src/composables/useLightState.js` | 5 灯状态机（computed），`ttsPlaying` / `httpFallback` 响应式状态 |
| `chatmoii/src/composables/useVoiceWs.js` | WS 连接 + 重连策略 + HTTP 降级 + 事件分发 |
| `chatmoii/src/components/MoiiChatView.vue` | UI 主组件：sendQuery 路由、TTS 播放/打断、ASR 事件处理 |
| `desktop-pet/src/petwidget.cpp` | Qt 端：光圈渲染、logo 帧切换、KWS 暂停/恢复、对话超时管理 |
| `desktop-pet/src/kwsworker.cpp` | sherpa-onnx 语音识别：唤醒词检测 + 对话模式 ASR |
| `desktop-pet/src/kwsworker.h` | KwsWorker 信号定义：`keywordDetected` / `speechStarted` / `asrTextReady` / `dialogueTimeout` |
| `desktop-pet/resources/sprites/` | 5 色 logo 精灵图（每色 6 帧） |

---

## 四、调试开关

```javascript
// MoiiChatView.vue
const useWs = ref(true)   // false = 强制 HTTP 降级（跳过 WS，直接走 /v1/chat-messages）
```

设为 `false` 可在不断开 WS 的情况下单独测试 HTTP 降级路径。测试完毕改回 `true`。
