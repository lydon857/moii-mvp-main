<script setup>
import { ref, nextTick, onMounted, onUnmounted } from 'vue'
import { useQtBridge } from '@/composables/useQtBridge'
import { useVoiceWs, agentState, wsState } from '@/composables/useVoiceWs'

const { onAsrEvent, sendDataToQt } = useQtBridge()
const voiceWs = useVoiceWs()

const messages = ref([])
const input = ref('')
const isRecording = ref(false)
const isStreaming = ref(false)
const recordError = ref('')
const listRef = ref(null)
const isOffline = ref(!navigator.onLine)
const micShake = ref(false)
const openMode = ref('')         // 'click' = 手动打开, '小墨' = 唤醒词打开
let pendingAssistantMsg = null   // 当前等待回复的 assistant 消息
let currentAudioEl = null        // 当前正在播放的 Audio 元素

const quickActions = ['今晚的机位状态', '续杯黑咖 · 冷萃', '昨晚战绩复盘']

function stopAllAudio() {
  if (currentAudioEl) {
    try { currentAudioEl.pause() } catch {}
    currentAudioEl.src = ''       // 释放底层音频资源
    currentAudioEl = null
  }
}

function playAudio(url) {
  stopAllAudio()
  const a = new Audio(url)
  a.onended = () => { currentAudioEl = null }
  a.onerror = () => { currentAudioEl = null }
  currentAudioEl = a
  a.play().catch(e => console.warn('[Audio] play failed:', e.message))
}

function scrollToBottom() {
  nextTick(() => {
    if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
  })
}

function nowTime() {
  return new Date().toLocaleTimeString('zh', { hour: '2-digit', minute: '2-digit' })
}

// ── 发送查询（语音 / 键盘统一入口）──────────────────────
function sendQuery(query) {
  if (!query.trim()) return

  // 如果上一轮还在等回复，先结束上一轮的 loading 状态
  if (pendingAssistantMsg && pendingAssistantMsg.loading) {
    pendingAssistantMsg.loading = false
    if (!pendingAssistantMsg.content) pendingAssistantMsg.content = '（已跳过）'
  }

  // 如果 agent 正在 speaking → 先打断 + 停播
  if (agentState.value === 'speaking') {
    stopAllAudio()
    voiceWs.interrupt()
  }

  isStreaming.value = true
  recordError.value = ''

  // 用户气泡
  messages.value.push({
    id: Date.now(), role: 'user', time: nowTime(), content: query,
  })
  scrollToBottom()

  // 占位 assistant 气泡
  pendingAssistantMsg = {
    id: Date.now() + 1, role: 'assistant', time: nowTime(),
    content: '', loading: true,
  }
  messages.value.push(pendingAssistantMsg)
  scrollToBottom()

  // 通过 WS 发送文本
  voiceWs.sendUserText(query)
}

function shakeMic() {
  micShake.value = true
  setTimeout(() => { micShake.value = false }, 600)
}

function showError(msg, duration = 3000) {
  recordError.value = msg
  setTimeout(() => { recordError.value = '' }, duration)
}

// 网络状态
function onOnline()  { isOffline.value = false }
function onOffline() { isOffline.value = true }

// ── 生命周期 ──────────────────────────────────────────────
let _unsubAsr = null
let _unsubs = []     // voiceWs 事件取消函数

onMounted(() => {
  window.addEventListener('online', onOnline)
  window.addEventListener('offline', onOffline)

  // WS 连接由 Qt chatOpen 事件驱动，不在 mount 时自动连接

  // ── WS 下行事件 ────────────────────────────────────────

  // agent_text → 填充 assistant 气泡
  _unsubs.push(voiceWs.on('agentText', (text) => {
    if (!text) {
      // 空回复 → 不显示
      if (pendingAssistantMsg) {
        pendingAssistantMsg.loading = false
        pendingAssistantMsg.content = ''
      }
      isStreaming.value = false
      return
    }
    if (pendingAssistantMsg) {
      pendingAssistantMsg.content = text
      pendingAssistantMsg.loading = false
    }
    scrollToBottom()
  }))

  // agent_audio → mp3 就绪，挂到 assistant 气泡 + 自动播放
  _unsubs.push(voiceWs.on('agentAudio', (blobUrl) => {
    // 释放旧消息的 Blob URL，防止内存泄漏
    if (pendingAssistantMsg?.audioUrl) {
      URL.revokeObjectURL(pendingAssistantMsg.audioUrl)
    }
    if (pendingAssistantMsg) {
      pendingAssistantMsg.audioUrl = blobUrl
    }
    // 自动播放最新的音频
    stopAllAudio()
    const a = new Audio(blobUrl)
    a.onended = () => {
      currentAudioEl = null
      URL.revokeObjectURL(blobUrl)  // 播放完毕释放 Blob URL
    }
    a.onerror = () => {
      currentAudioEl = null
      URL.revokeObjectURL(blobUrl)
    }
    currentAudioEl = a
    a.play().catch(e => console.warn('[Audio] autoplay blocked:', e.message))
    scrollToBottom()
  }))

  // agent_done → 标记流结束
  _unsubs.push(voiceWs.on('agentDone', () => {
    isStreaming.value = false
    scrollToBottom()
  }))

  // error → 显示在气泡
  _unsubs.push(voiceWs.on('error', (reason) => {
    if (reason === 'chat_failed') {
      if (pendingAssistantMsg) {
        pendingAssistantMsg.loading = false
        pendingAssistantMsg.error = true
        pendingAssistantMsg.content = '我没听清，再说一遍呗'
      }
    } else if (reason === 'tts_failed') {
      // 文字照常显示，无声
      if (pendingAssistantMsg) pendingAssistantMsg.loading = false
    } else {
      showError(`语音服务错误: ${reason}`)
      if (pendingAssistantMsg) pendingAssistantMsg.loading = false
    }
    isStreaming.value = false
    scrollToBottom()
  }))

  // ── Qt ASR 事件 ────────────────────────────────────────
  _unsubAsr = onAsrEvent(({ event, text }) => {
    if (event === 'chatOpen') {
      // Qt 窗口打开 → 建立 WS 连接，重置 UI 状态
      console.log('[MoiiChatView] chatOpen → connect WS')
      isRecording.value = false
      isStreaming.value = false
      recordError.value = ''
      voiceWs.connect()
    } else if (event === 'chatClose') {
      // Qt 窗口关闭（ESC / 超时 / 点击关闭）→ 断开 WS，重置 UI
      console.log('[MoiiChatView] chatClose → disconnect WS')
      isRecording.value = false
      isStreaming.value = false
      stopAllAudio()
      // 释放所有消息中的 Blob URL
      messages.value.forEach(m => {
        if (m.audioUrl) URL.revokeObjectURL(m.audioUrl)
      })
      messages.value = []
      pendingAssistantMsg = null
      voiceWs.close()
    } else if (event === 'wakeUp') {
      openMode.value = text || 'click'   // text = 'click' | '小墨' | 'continue'
      isRecording.value = true
    } else if (event === 'asrText') {
      // 发送识别到的文本
      sendQuery(text)
      if (openMode.value === 'click' || openMode.value === 'continue') {
        // 手动打开：保持录音状态，不退出对话模式，KWS 继续监听下一句
        isRecording.value = true
      } else {
        // 唤醒词打开：退出对话模式，回到唤醒词监听
        isRecording.value = false
        sendDataToQt({ type: 3 })
      }
    }
  })
})

onUnmounted(() => {
  window.removeEventListener('online', onOnline)
  window.removeEventListener('offline', onOffline)
  _unsubAsr?.()
  _unsubs.forEach(fn => fn())
  stopAllAudio()
  messages.value.forEach(m => {
    if (m.audioUrl) URL.revokeObjectURL(m.audioUrl)
  })
  messages.value = []
  pendingAssistantMsg = null
  voiceWs.close()
})

// ── 键盘输入 ──────────────────────────────────────────────
function send(text) {
  const t = (text || input.value).trim()
  if (!t || isOffline.value) return
  input.value = ''
  sendQuery(t)
}

function onKeydown(e) {
  if (e.key === 'Enter') { e.preventDefault(); send() }
}

// ── 手动麦克风按钮（桌宠场景下主要靠唤醒词，此按钮备用）──
function toggleMic() {
  if (isStreaming.value || isOffline.value) return
  if (isRecording.value) {
    // 正在录音 → 无操作（等 ASR 自然结束）
  } else {
    shakeMic()
    showError('请用唤醒词"小墨"开始对话')
  }
}
</script>

<template>
  <div class="chat-view">
    <!-- Top bar -->
    <div class="top-bar">
      <div class="session-info">
        <span class="session-dot" />
        <span class="session-text">本次会话 · {{ new Date().toLocaleTimeString('zh', { hour: '2-digit', minute: '2-digit' }) }} 起</span>
      </div>
      <button class="history-btn">⌛ 历史</button>
    </div>

    <!-- 离线 banner -->
    <div v-if="isOffline" class="offline-banner">已离线</div>

    <!-- Messages -->
    <div class="msg-area" ref="listRef">
      <div v-for="m in messages" :key="m.id" class="msg-row" :class="m.role">
        <div v-if="m.role === 'assistant'" class="avatar">M</div>
        <div class="msg-col" :class="m.role">
          <div class="bubble" :class="[m.role, { error: m.error }]">
            <span v-if="m.content">{{ m.content }}</span>
            <span v-if="m.loading" class="cursor-blink">▋</span>
          </div>
          <!-- 音频已自动播放，暂不显示手动播放按钮 -->
          <div class="msg-time">{{ m.time }}</div>
        </div>
      </div>
    </div>

    <!-- Quick actions（暂时屏蔽） -->

    <!-- Input -->
    <div class="input-bar">
      <button
        class="icon-btn"
        :class="{ recording: isRecording, shake: micShake, thinking: agentState === 'thinking', speaking: agentState === 'speaking' }"
        :disabled="isStreaming || isOffline"
        @click="toggleMic"
        :title="isRecording ? '正在聆听…' : '语音输入（唤醒词：小墨）'"
      >
        <!-- thinking：旋转加载圈 -->
        <svg v-if="agentState === 'thinking'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" class="spin">
          <circle cx="12" cy="12" r="10" stroke-opacity="0.25"/>
          <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
        </svg>
        <!-- 录音中 / listening：脉动麦克风 -->
        <svg v-else-if="isRecording" width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
          <rect x="6" y="6" width="12" height="12" rx="2"/>
        </svg>
        <!-- 默认：麦克风图标 -->
        <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <rect x="9" y="3" width="6" height="12" rx="3" />
          <path d="M5 11a7 7 0 0014 0M12 18v3" />
        </svg>
      </button>
      <button class="icon-btn" title="拍照">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 8h3l2-2h6l2 2h3v12H4V8z" />
          <circle cx="12" cy="14" r="4" />
        </svg>
      </button>
      <input
        v-model="input"
        class="text-input"
        :placeholder="isStreaming ? '回复中…' : isRecording ? '聆听中，也可输入文字…' : '告诉管家您需要什么'"
        :disabled="isOffline"
        @keydown="onKeydown"
      />
      <span v-if="recordError" class="record-error">{{ recordError }}</span>
      <button class="send-btn" :class="{ ready: input.trim() }" @click="send()" :disabled="isOffline">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 12l16-8-6 16-3-7-7-1z" />
        </svg>
      </button>
    </div>
  </div>
</template>

<style scoped>
.chat-view {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.top-bar {
  padding: 8px 14px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--moii-line);
  background: var(--moii-bg1);
  flex-shrink: 0;
}

.session-info {
  display: flex;
  align-items: center;
  gap: 6px;
}

.session-dot {
  width: 6px;
  height: 6px;
  border-radius: 99px;
  background: var(--moii-accent);
  box-shadow: 0 0 6px var(--moii-accent);
}

.session-text {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  letter-spacing: 0.1em;
}

.history-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  background: transparent;
  border: 1px solid var(--moii-line);
  color: var(--moii-text1);
  font-family: var(--moii-font-mono);
  font-size: 15px;
  letter-spacing: 0.08em;
  padding: 4px 8px;
  border-radius: 4px;
  cursor: pointer;
}

.history-btn:hover {
  background: var(--moii-bg2);
  border-color: var(--moii-line-strong);
}

/* Messages */
.msg-area {
  flex: 1;
  overflow-y: auto;
  padding: 14px 16px 8px;
  scrollbar-width: thin;
  scrollbar-color: rgba(255,255,255,0.08) transparent;
}

.msg-row {
  display: flex;
  gap: 8px;
  margin-bottom: 14px;
  align-items: flex-start;
}

.msg-row.user {
  flex-direction: row-reverse;
}

.avatar {
  width: 24px;
  height: 24px;
  border-radius: 6px;
  background: linear-gradient(135deg, color-mix(in oklch, var(--moii-accent) 40%, var(--moii-bg0)), var(--moii-bg0));
  border: 1px solid color-mix(in oklch, var(--moii-accent) 30%, transparent);
  color: var(--moii-accent);
  font-family: var(--moii-font-mono);
  font-size: 15px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 2px;
}

.msg-col {
  max-width: 85%;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.msg-col.user {
  align-items: flex-end;
}

.bubble {
  padding: 10px 12px;
  border-radius: 10px;
  font-size: 15px;
  line-height: 1.55;
  letter-spacing: 0.01em;
  white-space: pre-wrap;
  word-break: break-word;
}

.bubble.user {
  background: color-mix(in oklch, var(--moii-accent) 14%, transparent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 30%, transparent);
  color: var(--moii-text0);
}

.bubble.assistant {
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  color: var(--moii-text0);
}

.bubble.error {
  border-color: color-mix(in oklch, var(--moii-danger) 40%, transparent);
  color: var(--moii-danger);
}

.audio-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: color-mix(in oklch, var(--moii-accent) 12%, transparent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 25%, transparent);
  border-radius: 6px;
  color: var(--moii-accent);
  padding: 3px 8px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  cursor: pointer;
  margin-top: 2px;
}

.audio-btn:hover {
  background: color-mix(in oklch, var(--moii-accent) 20%, transparent);
  border-color: color-mix(in oklch, var(--moii-accent) 40%, transparent);
}

.audio-btn:active {
  transform: scale(0.95);
}

.msg-time {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.06em;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}

.cursor-blink {
  display: inline-block;
  animation: blink 0.8s step-start infinite;
  color: var(--moii-accent);
  margin-left: 1px;
}

/* Quick actions */
.quick-bar {
  padding: 4px 16px 8px;
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  border-top: 1px solid var(--moii-line);
}

.quick-btn {
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid var(--moii-line);
  color: var(--moii-text0);
  font-size: 15px;
  font-family: var(--moii-font-ui);
  padding: 6px 10px;
  border-radius: 999px;
  cursor: pointer;
  margin-top: 6px;
}

.quick-btn:hover {
  background: color-mix(in oklch, var(--moii-accent) 10%, transparent);
  border-color: color-mix(in oklch, var(--moii-accent) 25%, transparent);
}

/* Input bar */
.input-bar {
  padding: 10px 12px 12px;
  border-top: 1px solid var(--moii-line);
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--moii-bg1);
}

.icon-btn {
  width: 34px;
  height: 34px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
  color: var(--moii-text1);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.icon-btn:hover {
  color: var(--moii-accent);
  border-color: color-mix(in oklch, var(--moii-accent) 40%, transparent);
}

.icon-btn.recording {
  background: color-mix(in oklch, var(--moii-danger) 16%, transparent);
  border-color: color-mix(in oklch, var(--moii-danger) 50%, transparent);
  color: var(--moii-danger);
  animation: pulse-ring 1.2s ease-out infinite;
}

.icon-btn.thinking {
  background: color-mix(in oklch, var(--moii-accent) 16%, transparent);
  border-color: color-mix(in oklch, var(--moii-accent) 40%, transparent);
  color: var(--moii-accent);
}

.icon-btn.speaking {
  background: color-mix(in oklch, #3b82f6 16%, transparent);
  border-color: color-mix(in oklch, #3b82f6 40%, transparent);
  color: #3b82f6;
  animation: pulse-ring 1.2s ease-out infinite;
}

@keyframes pulse-ring {
  0%   { box-shadow: 0 0 0 0   color-mix(in oklch, var(--moii-danger) 35%, transparent); }
  70%  { box-shadow: 0 0 0 6px transparent; }
  100% { box-shadow: 0 0 0 0   transparent; }
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.spin {
  animation: spin 0.8s linear infinite;
}

/* 离线 banner */
.offline-banner {
  padding: 4px 0;
  text-align: center;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  letter-spacing: 0.08em;
  color: var(--moii-danger);
  background: color-mix(in oklch, var(--moii-danger) 10%, var(--moii-bg1));
  border-bottom: 1px solid color-mix(in oklch, var(--moii-danger) 30%, transparent);
  flex-shrink: 0;
}

/* 麦克风抖动 */
@keyframes shake {
  0%, 100% { transform: translateX(0); }
  20%  { transform: translateX(-3px); }
  40%  { transform: translateX(3px); }
  60%  { transform: translateX(-2px); }
  80%  { transform: translateX(2px); }
}

.icon-btn.shake {
  animation: shake 0.5s ease;
}

.record-error {
  display: flex;
  align-items: center;
  gap: 6px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-danger);
  white-space: nowrap;
  flex-shrink: 0;
  letter-spacing: 0.04em;
}

.retry-btn {
  background: transparent;
  border: 1px solid color-mix(in oklch, var(--moii-danger) 50%, transparent);
  color: var(--moii-danger);
  font-family: var(--moii-font-mono);
  font-size: 15px;
  padding: 1px 6px;
  border-radius: 4px;
  cursor: pointer;
  letter-spacing: 0.04em;
}

.retry-btn:hover {
  background: color-mix(in oklch, var(--moii-danger) 12%, transparent);
}

.text-input {
  flex: 1;
  height: 34px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
  color: var(--moii-text0);
  font-family: var(--moii-font-ui);
  font-size: 15px;
  padding: 0 12px;
  outline: none;
  box-sizing: border-box;
}

.text-input::placeholder {
  color: var(--moii-text2);
}

.text-input:focus {
  border-color: var(--moii-line-strong);
}

.send-btn {
  width: 34px;
  height: 34px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
  color: var(--moii-text2);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  transition: all 0.15s ease;
}

.send-btn.ready {
  background: var(--moii-accent);
  border-color: var(--moii-accent);
  color: #05070B;
}

.send-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
</style>
