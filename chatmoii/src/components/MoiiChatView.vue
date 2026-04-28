<script setup>
import { ref, nextTick, onMounted, onUnmounted } from 'vue'
import { useQtBridge } from '@/composables/useQtBridge'
import { streamChat, transcribeAudio } from '@/api/langgraph'
import { useRecorder } from '@/composables/useRecorder'

const { onAsrEvent } = useQtBridge()

const messages = ref([])
const input = ref('')
const isRecording = ref(false)
const isTranscribing = ref(false)
const isStreaming = ref(false)
const recordError = ref('')
const listRef = ref(null)
const conversationId = ref('')

const quickActions = ['今晚的机位状态', '续杯黑咖 · 冷萃', '昨晚战绩复盘']

function scrollToBottom() {
  nextTick(() => {
    if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
  })
}

async function handleQuery(query) {
  if (!query.trim()) return
  isStreaming.value = true
  messages.value.push({ id: Date.now(), role: 'user', time: new Date().toLocaleTimeString('zh', { hour: '2-digit', minute: '2-digit' }), content: query })
  scrollToBottom()

  const assistantMsg = { id: Date.now() + 1, role: 'assistant', time: new Date().toLocaleTimeString('zh', { hour: '2-digit', minute: '2-digit' }), content: '', loading: true }
  messages.value.push(assistantMsg)
  scrollToBottom()

  await streamChat({
    query,
    conversationId: conversationId.value,
    onChunk(chunk, convId) {
      assistantMsg.content += chunk
      if (convId) conversationId.value = convId
      scrollToBottom()
    },
    onEnd() {
      assistantMsg.loading = false
      isStreaming.value = false
      scrollToBottom()
    },
    onError(err) {
      assistantMsg.content = assistantMsg.content || '请求失败，请重试'
      assistantMsg.loading = false
      assistantMsg.error = true
      isStreaming.value = false
      console.error('[streamChat]', err)
    },
  })
}

// Qt ASR
let _unsubAsr = null
onMounted(() => {
  _unsubAsr = onAsrEvent(({ event, text }) => {
    if (event === 'wakeUp') isRecording.value = true
    else if (event === 'asrText') {
      isRecording.value = false
      handleQuery(text)
    }
  })
})
onUnmounted(() => {
  _unsubAsr?.()
  if (isRecording.value) recorder.stop()
})

// Recorder
const recorder = useRecorder({
  onStart() {
    isRecording.value = true
    recordError.value = ''
  },
  async onStop(duration, blob) {
    isRecording.value = false
    isTranscribing.value = true
    try {
      const res = await transcribeAudio(blob)
      const text = res?.text?.trim() || res?.transcript?.trim() || ''
      if (text) {
        await handleQuery(text)
      } else {
        recordError.value = '未识别到语音，请重试'
        setTimeout(() => { recordError.value = '' }, 3000)
      }
    } catch (err) {
      console.error('[transcribeAudio]', err)
      recordError.value = '语音识别失败，请重试'
      setTimeout(() => { recordError.value = '' }, 3000)
    } finally {
      isTranscribing.value = false
    }
  },
  onError(msg) {
    isRecording.value = false
    recordError.value = msg || '录音失败'
    setTimeout(() => { recordError.value = '' }, 3000)
  },
})

function toggleMic() {
  if (isStreaming.value || isTranscribing.value) return
  if (isRecording.value) {
    recorder.stop()
  } else {
    recordError.value = ''
    recorder.start()
  }
}

function send(text) {
  const t = (text || input.value).trim()
  if (!t || isStreaming.value) return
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
        :class="{ recording: isRecording, transcribing: isTranscribing }"
        :disabled="isStreaming || isTranscribing"
        @click="toggleMic"
        :title="isRecording ? '点击停止录音' : '语音输入'"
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
        :disabled="isStreaming || isRecording || isTranscribing"
        @keydown="onKeydown"
      />
      <span v-if="recordError" class="record-error">{{ recordError }}</span>
      <button class="send-btn" :class="{ ready: input.trim() }" @click="send()" :disabled="isStreaming">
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

.record-error {
  font-family: var(--moii-font-mono);
  font-size: 10px;
  color: var(--moii-danger);
  white-space: nowrap;
  flex-shrink: 0;
  letter-spacing: 0.04em;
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
