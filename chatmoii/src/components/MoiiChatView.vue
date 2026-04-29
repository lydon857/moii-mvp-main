<script setup>
import { ref, nextTick, onMounted, onUnmounted } from 'vue'
import { useQtBridge } from '@/composables/useQtBridge'
import { streamChat, transcribeAudio, synthesizeAudio } from '@/api/langgraph'
import { useRecorder } from '@/composables/useRecorder'

const { onAsrEvent, sendDataToQt } = useQtBridge()

const messages = ref([])
const input = ref('')
const isRecording = ref(false)
const isTranscribing = ref(false)
const isStreaming = ref(false)
const recordError = ref('')
const listRef = ref(null)
const conversationId = ref('')
const isPlaying = ref(false)
const isOffline = ref(!navigator.onLine)
const sttDegraded = ref(false)       // STT 501 降级：允许手打字
const micShake = ref(false)          // 麦克风抖动动画
const canRetry = ref(false)          // 是否可重试 STT
let currentAudio = null
let _lastVoiceBlob = null            // 缓存最近一次录音，用于重试

const quickActions = ['今晚的机位状态', '续杯黑咖 · 冷萃', '昨晚战绩复盘']

function scrollToBottom() {
  nextTick(() => {
    if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
  })
}

async function handleQuery(query, modality = 'text') {
  if (!query.trim()) return
  isStreaming.value = true
  messages.value.push({ id: Date.now(), role: 'user', time: new Date().toLocaleTimeString('zh', { hour: '2-digit', minute: '2-digit' }), content: query })
  scrollToBottom()

  const assistantMsg = { id: Date.now() + 1, role: 'assistant', time: new Date().toLocaleTimeString('zh', { hour: '2-digit', minute: '2-digit' }), content: '', loading: true }
  messages.value.push(assistantMsg)
  scrollToBottom()

  const doChat = (retry = false) => streamChat({
    query,
    conversationId: conversationId.value,
    inputModality: modality,
    onChunk(chunk, convId) {
      assistantMsg.content += chunk
      if (convId) conversationId.value = convId
      scrollToBottom()
    },
    onEnd() {
      assistantMsg.loading = false
      isStreaming.value = false
      scrollToBottom()
      // 语音输入时自动合成并播放回复语音
      if (modality === 'voice' && assistantMsg.content) {
        playTTS(assistantMsg.content)
      }
    },
    onError(err) {
      const status = err?.response?.status || 0
      console.error('[streamChat]', status, err)

      // 5xx 且未重试过 → 500ms 后重试 1 次
      if (status >= 500 && !retry) {
        assistantMsg.content = ''
        setTimeout(() => doChat(true), 500)
        return
      }

      assistantMsg.loading = false
      assistantMsg.error = true
      isStreaming.value = false
      assistantMsg.content = assistantMsg.content || '系统开小差了，你去前台问一下吧'
    },
  })

  await doChat()
}

async function playTTS(text) {
  try {
    stopTTS()
    isPlaying.value = true
    const mp3Blob = await synthesizeAudio(text)
    const url = URL.createObjectURL(mp3Blob)
    currentAudio = new Audio(url)
    currentAudio.onended = () => {
      URL.revokeObjectURL(url)
      isPlaying.value = false
      currentAudio = null
    }
    currentAudio.onerror = () => {
      URL.revokeObjectURL(url)
      isPlaying.value = false
      currentAudio = null
      console.error('[playTTS] 播放失败')
    }
    await currentAudio.play()
  } catch (err) {
    isPlaying.value = false
    console.error('[playTTS]', err)
  }
}

function stopTTS() {
  if (currentAudio) {
    currentAudio.pause()
    currentAudio.onended = null
    currentAudio.onerror = null
    currentAudio = null
    isPlaying.value = false
  }
}

function shakeMic() {
  micShake.value = true
  setTimeout(() => { micShake.value = false }, 600)
}

function showError(msg, duration = 3000) {
  recordError.value = msg
  setTimeout(() => { recordError.value = '' }, duration)
}

// 网络状态监听
function onOnline()  { isOffline.value = false }
function onOffline() { isOffline.value = true }

// Qt ASR
let _unsubAsr = null
onMounted(() => {
  window.addEventListener('online', onOnline)
  window.addEventListener('offline', onOffline)
  _unsubAsr = onAsrEvent(({ event, text }) => {
    if (event === 'wakeUp') isRecording.value = true
    else if (event === 'asrText') {
      isRecording.value = false
      // 通知 Qt 退出对话模式，回到唤醒词监听
      sendDataToQt({ type: 3 })
      handleQuery(text, 'voice')
    }
  })
})
onUnmounted(() => {
  window.removeEventListener('online', onOnline)
  window.removeEventListener('offline', onOffline)
  _unsubAsr?.()
  if (isRecording.value) recorder.stop()
  stopTTS()
})

// STT 重试
async function retryTranscribe() {
  if (!_lastVoiceBlob) return
  recordError.value = ''
  await doTranscribe(_lastVoiceBlob)
}

async function doTranscribe(blob) {
  _lastVoiceBlob = blob
  canRetry.value = false
  isTranscribing.value = true
  try {
    const res = await transcribeAudio(blob)
    const text = res?.text?.trim() || res?.transcript?.trim() || ''
    if (text) {
      _lastVoiceBlob = null
      await handleQuery(text, 'voice')
    } else {
      // 识别空 text → 麦克风抖动 + 提示
      shakeMic()
      showError('没听清，再说一次')
    }
  } catch (err) {
    const status = err?.response?.status || 0
    console.error('[transcribeAudio]', status, err)

    if (status === 504) {
      canRetry.value = true
      showError('网络慢了，重试一下？', 5000)
    } else if (status === 501) {
      sttDegraded.value = true
      showError('语音暂不可用，请手动输入', 5000)
    } else if (status === 413) {
      showError('录太长了，最多 15 秒哦')
    } else {
      canRetry.value = true
      showError('语音识别失败，请重试')
    }
  } finally {
    isTranscribing.value = false
  }
}

// Recorder
const recorder = useRecorder({
  onStart() {
    isRecording.value = true
    recordError.value = ''
  },
  async onStop(duration, blob) {
    isRecording.value = false
    // VAD 静默停止且没说过话 → 静默回到空闲，不上传
    if (!blob) return
    await doTranscribe(blob)
  },
  onError(msg) {
    isRecording.value = false
    showError(msg || '录音失败')
  },
})

function toggleMic() {
  if (isStreaming.value || isTranscribing.value || isOffline.value || sttDegraded.value) return
  if (isRecording.value) {
    recorder.stop()
  } else {
    recordError.value = ''
    recorder.start()
  }
}

function send(text) {
  const t = (text || input.value).trim()
  if (!t || isStreaming.value || isOffline.value) return
  input.value = ''
  handleQuery(t)
}

function onKeydown(e) {
  if (e.key === 'Enter') { e.preventDefault(); send() }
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
          <div class="msg-time">{{ m.time }}</div>
        </div>
      </div>
    </div>

    <!-- Quick actions -->
    <div class="quick-bar">
      <button v-for="q in quickActions" :key="q" class="quick-btn" @click="send(q)">{{ q }}</button>
    </div>

    <!-- Input -->
    <div class="input-bar">
      <button
        class="icon-btn"
        :class="{ recording: isRecording, transcribing: isTranscribing, shake: micShake }"
        :disabled="isStreaming || isTranscribing || isOffline || sttDegraded"
        @click="toggleMic"
        :title="sttDegraded ? '语音暂不可用' : isRecording ? '点击停止录音' : '语音输入'"
      >
        <!-- 转写中：旋转加载圈 -->
        <svg v-if="isTranscribing" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" class="spin">
          <circle cx="12" cy="12" r="10" stroke-opacity="0.25"/>
          <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
        </svg>
        <!-- 录音中：停止方块 -->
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
        :placeholder="isRecording ? '正在聆听…' : isTranscribing ? '识别中…' : '告诉管家您需要什么'"
        :disabled="isStreaming || isRecording || isTranscribing || isOffline"
        @keydown="onKeydown"
      />
      <span v-if="recordError" class="record-error">
        {{ recordError }}
        <button v-if="canRetry && !isTranscribing" class="retry-btn" @click="retryTranscribe">重试</button>
      </span>
      <button class="send-btn" :class="{ ready: input.trim() }" @click="send()" :disabled="isStreaming || isOffline">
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
  font-size: 10px;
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
  font-size: 10px;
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
  font-size: 10px;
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
  font-size: 13px;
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

.msg-time {
  font-family: var(--moii-font-mono);
  font-size: 9px;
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
  font-size: 11px;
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

.icon-btn.transcribing {
  background: color-mix(in oklch, var(--moii-accent) 16%, transparent);
  border-color: color-mix(in oklch, var(--moii-accent) 40%, transparent);
  color: var(--moii-accent);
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
  font-size: 10px;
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
  font-size: 10px;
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
  font-size: 9px;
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
  font-size: 12px;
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
