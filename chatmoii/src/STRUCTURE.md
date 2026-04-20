# 项目结构说明

## 目录结构

```
src/
├── api/
│   └── chat.js              # Dify 流式对话 API 封装
├── components/
│   ├── ChatHeader.vue        # 顶部状态栏组件
│   ├── ChatMessages.vue      # 消息列表组件
│   └── ChatInput.vue         # 底部输入区组件
├── App.vue                   # 根组件（状态管理 + 组件编排）
├── main.js                   # Vue 应用入口
└── STRUCTURE.md              # 本文件
```

---

## 各文件职责

### `api/chat.js`
- **职责**：封装对 Dify `/v1/chat-messages` 的流式 HTTP 请求
- **关键点**：使用 axios `onDownloadProgress` 实现浏览器端 SSE 流式读取，逐行解析 `data: {...}` 格式
- **对外接口**：`streamChat({ query, conversationId, onChunk, onEnd, onError })`
  - `onChunk(answer, conversationId)` — 每收到一段文字触发
  - `onEnd(usage)` — 消息结束，携带 token 用量
  - `onError(err)` — 请求失败

---

### `components/ChatHeader.vue`
- **职责**：显示 Agent 名称、版本、在线状态、token/延迟/查询次数统计
- **Props**：`stats { tokens, latency, queries, ctx }`
- **Emits**：`clear` — 点击 × 按钮时通知父组件清空消息

---

### `components/ChatMessages.vue`
- **职责**：渲染所有消息，支持 4 种消息类型
  - `user` — 用户文字气泡（右侧紫色）
  - `ai` — AI 流式回复（左侧，支持多行换行）
  - `system` — 系统状态提示（录音状态、错误提示等）
  - `voice` — 用户语音气泡（带波形动画）
- **Props**：`messages Array`
- **Expose**：`scrollToBottom()` — 父组件可调用强制滚动到底部

---

### `components/ChatInput.vue`
- **职责**：底部输入区，包含文字输入、语音录音、快捷操作三个区域
- **内部状态**：`inputText`、`isVoiceMode`、`isRecording`、录音计时器
- **Emits**：
  - `send(content)` — 用户发送文字（含快捷操作）
  - `voice-start` — 开始录音
  - `voice-end(duration)` — 录音结束，携带时长（秒）

---

### `App.vue`
- **职责**：根组件，不含 UI 细节，只做状态管理和事件桥接
- **持有状态**：`messages`、`stats`、`conversationId`
- **核心逻辑**：
  - `handleSend` — 追加用户消息 → 创建 AI 占位 → 调用 `streamChat` → 流式更新
  - `handleVoiceStart` — 追加「正在聆听」系统消息
  - `handleVoiceEnd` — 追加「识别完成」系统消息 + 语音气泡

---

## 数据流

```
用户操作
  │
  ▼
ChatInput.vue  →  emit('send', content)
                  emit('voice-start')
                  emit('voice-end', duration)
  │
  ▼
App.vue        →  handleSend / handleVoiceStart / handleVoiceEnd
  │                    │
  │              streamChat() ←── api/chat.js
  │                    │
  │              messages.value 更新
  │
  ▼
ChatMessages.vue  （响应式渲染，自动更新）
ChatHeader.vue    （stats 统计同步更新）
```
