<script setup>
import { ref, reactive, nextTick, onMounted, onUnmounted, triggerRef } from 'vue'
import { useQtBridge } from '@/composables/useQtBridge'
import { useVoiceWs, agentState, wsState } from '@/composables/useVoiceWs'
import { useXunfeiAsr, asrState } from '@/composables/useXunfeiAsr'

const { onAsrEvent, sendDataToQt } = useQtBridge()
const voiceWs = useVoiceWs()
const xunfeiAsr = useXunfeiAsr()

const messages = ref([])
const input = ref('')
const isRecording = ref(false)
const isStreaming = ref(false)
const recordError = ref('')
const interimText = ref('')      // 讯飞实时识别中间结果
const listRef = ref(null)
const isOffline = ref(!navigator.onLine)
const sessionTime = ref(nowTime())
const voiceMode = ref(1)         // 1=本地模型(Qt KWS), 2=科大讯飞
let pendingAssistantMsg = null   // 当前等待回复的 assistant 消息
let currentAudioEl = null        // 当前正在播放的 Audio 元素

const quickActions = ['今晚的机位状态', '续杯黑咖 · 冷萃', '昨晚战绩复盘']

function stopAllAudio(resumeKws = true) {
  if (currentAudioEl) {
    try { currentAudioEl.pause() } catch {}
    currentAudioEl.src = ''       // 释放底层音频资源
    currentAudioEl = null
  }
  // 恢复 KWS 监听（窗口关闭时不需要恢复，由 Qt 端 dialogClosed 统一处理）
  if (resumeKws) {
    sendDataToQt({ type: 4, data: { pause: false } })
  }
}

function playAudio(url) {
  stopAllAudio()
  // 暂停 KWS 监听，防止 TTS 音频被麦克风拾音导致回声循环
  sendDataToQt({ type: 4, data: { pause: true } })
  const a = new Audio(url)
  a.onended = () => {
    currentAudioEl = null
    sendDataToQt({ type: 4, data: { pause: false } })
  }
  a.onerror = () => {
    currentAudioEl = null
    sendDataToQt({ type: 4, data: { pause: false } })
  }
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

  // 通过 WS 发送文本（未连接时提示错误）
  if (wsState.value !== 'connected') {
    pendingAssistantMsg.loading = false
    pendingAssistantMsg.content = '后端未连接，请检查网络'
    pendingAssistantMsg.error = true
    isStreaming.value = false
    triggerRef(messages)
    return
  }
  voiceWs.sendUserText(query)

  // 超时保护：60s 内没收到任何回复才提示超时
  const timeoutMsg = pendingAssistantMsg
  setTimeout(() => {
    if (isStreaming.value && timeoutMsg?.loading && !timeoutMsg.content) {
      timeoutMsg.loading = false
      timeoutMsg.content = '（请求超时）'
      isStreaming.value = false
      triggerRef(messages)
    }
  }, 60000)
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

// ── 页面隐藏/关闭时清理录音状态 ─────────────────────────
function cleanupRecording() {
  if (isRecording.value) {
    if (voiceMode.value === 2) {
      xunfeiAsr.cleanup()
    } else {
      sendDataToQt({ type: 4, data: { pause: true } })
    }
    isRecording.value = false
    interimText.value = ''
  }
  stopAllAudio(false)  // 窗口关闭时不发 resume，由 Qt 端 dialogClosed 统一处理
  if (isStreaming.value) {
    isStreaming.value = false
    if (pendingAssistantMsg?.loading) {
      pendingAssistantMsg.loading = false
      if (!pendingAssistantMsg.content) pendingAssistantMsg.content = ''
      triggerRef(messages)
    }
  }
}

function onVisibilityChange() {
  if (document.hidden) cleanupRecording()
}

function onBeforeUnload() {
  cleanupRecording()
}

onMounted(async () => {
  window.addEventListener('online', onOnline)
  window.addEventListener('offline', onOffline)
  document.addEventListener('visibilitychange', onVisibilityChange)
  window.addEventListener('beforeunload', onBeforeUnload)

  // 读取 voiceMode 配置（1=本地模型, 2=科大讯飞）
  try {
    const res = await fetch('/api/config')
    const cfg = await res.json()
    voiceMode.value = cfg.voiceMode || 1
  } catch {
    // Chrome 开发模式下从 .env 读取
    voiceMode.value = Number(import.meta.env.VITE_VOICE_MODE) || 1
  }

  // 连接后端 WS（用于发送文本和接收回复）
  voiceWs.connect()

  // ── WS 下行事件 ────────────────────────────────────────

  // agent_text → 填充 assistant 气泡
  _unsubs.push(voiceWs.on('agentText', (text) => {
    if (!text) {
      if (pendingAssistantMsg) {
        pendingAssistantMsg.loading = false
        pendingAssistantMsg.content = ''
      }
      isStreaming.value = false
      triggerRef(messages)
      return
    }
    if (pendingAssistantMsg) {
      pendingAssistantMsg.content = text
      pendingAssistantMsg.loading = false
    }
    triggerRef(messages)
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
    // 暂停 KWS，防止 TTS 回声被识别
    sendDataToQt({ type: 4, data: { pause: true } })
    const a = new Audio(blobUrl)
    a.onended = () => {
      currentAudioEl = null
      URL.revokeObjectURL(blobUrl)
      sendDataToQt({ type: 4, data: { pause: false } })
    }
    a.onerror = () => {
      currentAudioEl = null
      URL.revokeObjectURL(blobUrl)
      sendDataToQt({ type: 4, data: { pause: false } })
    }
    currentAudioEl = a
    a.play().catch(e => console.warn('[Audio] autoplay blocked:', e.message))
    scrollToBottom()
  }))

  // agent_done → 标记流结束
  _unsubs.push(voiceWs.on('agentDone', () => {
    isStreaming.value = false
    triggerRef(messages)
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
      if (pendingAssistantMsg) pendingAssistantMsg.loading = false
    } else {
      showError(`语音服务错误: ${reason}`)
      if (pendingAssistantMsg) pendingAssistantMsg.loading = false
    }
    isStreaming.value = false
    triggerRef(messages)
    scrollToBottom()
  }))

  // ── Qt ASR 事件 ────────────────────────────────────────
  _unsubAsr = onAsrEvent(({ event, text }) => {
    if (event === 'windowClose') {
      // Qt 关闭聊天窗口（ESC / 点关闭）→ 清理录音和播放
      cleanupRecording()
    } else if (event === 'wakeUp') {
      sessionTime.value = nowTime()
      // 唤醒词只打开窗口，不自动录音，用户需手动点击麦克风
    } else if (event === 'asrText') {
      // 本地模型推送的识别文本（voiceMode=1 且用户已开启录音时才处理）
      if (voiceMode.value === 1 && isRecording.value && text.trim()) {
        sendQuery(text.trim())
      }
    }
  })
})

onUnmounted(() => {
  window.removeEventListener('online', onOnline)
  window.removeEventListener('offline', onOffline)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  window.removeEventListener('beforeunload', onBeforeUnload)
  _unsubAsr?.()
  _unsubs.forEach(fn => fn())
  cleanupRecording()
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

// ── 麦克风按钮：手动开启/关闭语音监听 ────────────────────
function toggleMic() {
  if (isStreaming.value || isOffline.value) return

  if (isRecording.value) {
    // ── 停止录音 ──
    if (voiceMode.value === 2) {
      xunfeiAsr.stop()
    } else {
      // voiceMode=1：通知 Qt 停止本地 ASR 监听
      isRecording.value = false
      sendDataToQt({ type: 4, data: { pause: true } })
    }
  } else {
    // ── 开始录音 ──
    isRecording.value = true
    interimText.value = ''
    recordError.value = ''

    if (voiceMode.value === 2) {
      // 科大讯飞实时语音识别
      xunfeiAsr.start({
        onStart: () => {
          console.log('[MoiiChat] 讯飞 ASR 开始录音')
        },
        onInterim: (text) => {
          interimText.value = text
        },
        onResult: (text) => {
          interimText.value = ''
          isRecording.value = false
          if (text.trim()) sendQuery(text.trim())
        },
        onError: (msg) => {
          isRecording.value = false
          interimText.value = ''
          showError(msg)
        },
        onEnd: () => {
          isRecording.value = false
          interimText.value = ''
        },
      })
    } else {
      // voiceMode=1：通知 Qt 开始本地模型 ASR 监听
      sendDataToQt({ type: 4, data: { pause: false } })
    }
  }
}
</script>

<template>
  <div class="chat-view">
    <!-- Top bar -->
    <div class="top-bar">
      <div class="session-info">
        <span class="session-dot" />
        <span class="session-text">本次会话 · {{ sessionTime }} 起</span>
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
        :class="{ recording: isRecording, thinking: agentState === 'thinking', speaking: agentState === 'speaking' }"
        :disabled="isStreaming || isOffline"
        @click="toggleMic"
        :title="isRecording ? '点击停止录音' : '点击开始语音输入'"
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
<!--      <button class="icon-btn" title="拍照">-->
<!--        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">-->
<!--          <path d="M4 8h3l2-2h6l2 2h3v12H4V8z" />-->
<!--          <circle cx="12" cy="14" r="4" />-->
<!--        </svg>-->
<!--      </button>-->
      <input
        v-model="input"
        class="text-input"
        :placeholder="isStreaming ? '回复中…' : isRecording ? (interimText || '聆听中，点击麦克风停止…') : '告诉小墨您需要什么'"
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
