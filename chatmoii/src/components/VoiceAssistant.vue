<!--
  VoiceAssistant.vue — 语音助手主界面

  状态：
    idle      — 待机，显示大麦克风按钮
    recording — 正在录音，麦克风按钮带光晕脉冲动画
    thinking  — 处理中（录音结束到 AI 回复完成）
-->
<script setup>
import { ref, computed, nextTick, onMounted, onUnmounted } from 'vue'
import { useRecorder } from '@/composables/useRecorder'
import { useQtBridge } from '@/composables/useQtBridge'
import { transcribeAudio, streamChat } from '@/api/langgraph'

const { sendDataToQt, onAsrEvent } = useQtBridge()

const isThinking   = ref(false)
const isRecording  = ref(false)
const recordError  = ref('')
const messages     = ref([])   // { role: 'user'|'assistant', content: string, loading?: bool }
const listRef      = ref(null)
const conversationId = ref('')

function scrollToBottom() {
  nextTick(() => {
    if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
  })
}

// ── 共用：拿到文本后走流式对话 ──────────────────────────
async function handleQuery(query) {
  if (!query.trim()) {
    isThinking.value = false
    return
  }
  isThinking.value = true

  messages.value.push({ role: 'user', content: query })
  scrollToBottom()

  const assistantMsg = { role: 'assistant', content: '', loading: true }
  messages.value.push(assistantMsg)
  scrollToBottom()

  await streamChat({
    query,
    conversationId: conversationId.value,
    inputModality: 'voice',
    onChunk(chunk, convId) {
      assistantMsg.content += chunk
      if (convId) conversationId.value = convId
      scrollToBottom()
    },
    onEnd() {
      assistantMsg.loading = false
      isThinking.value = false
      scrollToBottom()
    },
    onError(err) {
      assistantMsg.content = assistantMsg.content || '请求失败，请重试'
      assistantMsg.loading = false
      assistantMsg.error   = true
      isThinking.value     = false
      console.error('[streamChat]', err)
    },
  })
}

// ── Qt ASR 对话模式：唤醒后直接接收识别文本 ────────────────
let _unsubAsr = null
onMounted(() => {
  _unsubAsr = onAsrEvent(({ event, text }) => {
    if (event === 'wakeUp') {
      isRecording.value = true   // 显示"正在听"状态
    } else if (event === 'asrText') {
      isRecording.value = false
      handleQuery(text)
    }
  })
})
onUnmounted(() => {
  _unsubAsr?.()
})

const recorder = useRecorder({
  onStart() {
    isRecording.value = true
  },
  async onStop(duration, blob) {
    isRecording.value = false
    isThinking.value  = true

    // ── 1. 转录音频 ──────────────────────────────────
    let query = ''
    try {
      const res = await transcribeAudio(blob)
      query = res?.text || res?.transcript || ''
    } catch (err) {
      console.error('[transcribeAudio]', err)
      recordError.value = '转录失败，请重试'
      setTimeout(() => { recordError.value = '' }, 3000)
      isThinking.value = false
      return
    }

    await handleQuery(query)
  },
  onError(msg) {
    isRecording.value = false
    recordError.value = msg
    setTimeout(() => { recordError.value = '' }, 3000)
  },
})

const statusText = computed(() => {
  if (recordError.value)  return recordError.value
  if (isThinking.value)   return '处理中...'
  if (isRecording.value)  return '正在听...'
  return '说句话就行'
})

const statusClass = computed(() => {
  if (recordError.value)                    return 'error'
  if (isRecording.value || isThinking.value) return 'active'
  return 'idle'
})

function toggleRecord() {
  if (isThinking.value) return
  if (isRecording.value) {
    recorder.stop()
  } else {
    recordError.value = ''
    recorder.start()
  }
}

function goToChat() {
  sendDataToQt({ type: 2, data: { status: 'keyboard' } })
}
</script>

<template>
  <div class="voice-assistant">

    <!-- 顶部状态胶囊 -->
    <div class="status-pill">
      <span class="pill-dot" :class="{ active: isRecording || isThinking }"></span>
      <span class="pill-text">就绪 · 说句话就行</span>
    </div>

    <!-- 消息列表 -->
    <div v-if="messages.length" class="msg-list" ref="listRef">
      <div
        v-for="(msg, i) in messages"
        :key="i"
        class="msg-item"
        :class="msg.role"
      >
        <template v-if="msg.role === 'user'">
          <div class="msg-bubble user-bubble">{{ msg.content }}</div>
        </template>
        <template v-else>
          <div class="msg-avatar">M</div>
          <div class="msg-bubble ai-bubble" :class="{ error: msg.error }">
            <span v-if="msg.content">{{ msg.content }}</span>
            <span v-if="msg.loading" class="cursor-blink">▋</span>
          </div>
        </template>
      </div>
    </div>

    <!-- 大麦克风按钮 -->
    <div class="mic-wrapper" :class="{ recording: isRecording, thinking: isThinking }">
      <div class="wave wave-1"></div>
      <div class="wave wave-2"></div>
      <div class="wave wave-3"></div>
      <div class="mic-ring"></div>
      <button
        class="mic-btn"
        :class="{ recording: isRecording, thinking: isThinking }"
        @click="toggleRecord"
      >
        <svg width="26" height="26" viewBox="0 0 24 24" fill="currentColor">
          <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm-1-9c0-.55.45-1 1-1s1 .45 1 1v6c0 .55-.45 1-1 1s-1-.45-1-1V5zm6 6c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
        </svg>
      </button>
    </div>

    <!-- 状态文字 -->
    <p class="status-text" :class="statusClass">{{ statusText }}</p>

    <!-- 键盘切换按钮 -->
    <button class="keyboard-btn" @click="goToChat()">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
        <path d="M20 5H4c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm-9 3h2v2h-2V8zm0 3h2v2h-2v-2zM8 8h2v2H8V8zm0 3h2v2H8v-2zm-1 5H5v-2h2v2zm10 0H7v-2h10v2zm0-3h-2v-2h2v2zm0-3h-2V8h2v2zm-3 3h-2v-2h2v2zm0-3h-2V8h2v2z"/>
      </svg>
    </button>

  </div>
</template>

<style scoped>
.voice-assistant {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  width: 100%;
  height: 100dvh;
  padding: 20px 12px;
  background: var(--moii-bg0);
}

/* ── 顶部状态胶囊 ── */
.status-pill {
  display: flex;
  align-items: center;
  gap: 6px;
  background: var(--moii-bg1);
  border: 1px solid var(--moii-line-strong);
  border-radius: 50px;
  padding: 7px 16px;
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  flex-shrink: 0;
}

.pill-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--moii-text2);
  flex-shrink: 0;
  transition: background 0.3s;
}

.pill-dot.active {
  background: var(--moii-accent);
  box-shadow: 0 0 6px var(--moii-accent);
}

.pill-text {
  font-family: var(--moii-font-mono);
  font-size: 11px;
  font-weight: 400;
  color: var(--moii-text1);
  letter-spacing: 0.1em;
  white-space: nowrap;
}

/* ── 消息列表 ── */
.msg-list {
  width: 100%;
  max-width: 680px;
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 0 4px;
  scrollbar-width: thin;
  scrollbar-color: rgba(255,255,255,0.08) transparent;
}

.msg-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.msg-item.user      { justify-content: flex-end; }
.msg-item.assistant { justify-content: flex-start; }

.msg-avatar {
  width: 24px;
  height: 24px;
  border-radius: 6px;
  background: linear-gradient(135deg, color-mix(in oklch, var(--moii-accent) 40%, var(--moii-bg0)), var(--moii-bg0));
  border: 1px solid color-mix(in oklch, var(--moii-accent) 30%, transparent);
  color: var(--moii-accent);
  font-family: var(--moii-font-mono);
  font-size: 10px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 2px;
}

.msg-bubble {
  max-width: 80%;
  padding: 10px 12px;
  border-radius: 10px;
  font-size: 13px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
}

.user-bubble {
  background: color-mix(in oklch, var(--moii-accent) 14%, transparent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 30%, transparent);
  color: var(--moii-text0);
}

.ai-bubble {
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  color: var(--moii-text0);
}

.ai-bubble.error {
  border-color: color-mix(in oklch, var(--moii-danger) 40%, transparent);
  color: var(--moii-danger);
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50%       { opacity: 0; }
}

.cursor-blink {
  display: inline-block;
  animation: blink 0.8s step-start infinite;
  color: var(--moii-accent);
  margin-left: 1px;
}

/* ── 麦克风按钮区域 ── */
.mic-wrapper {
  position: relative;
  width: 100px;
  height: 100px;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: visible;
  flex-shrink: 0;
}

.wave {
  position: absolute;
  border-radius: 50%;
  border: 1.5px solid color-mix(in oklch, var(--moii-accent) 50%, transparent);
  opacity: 0;
  pointer-events: none;
}

.wave-1 { inset: 0; }
.wave-2 { inset: -4px; }
.wave-3 { inset: -8px; }

.mic-wrapper.recording .wave-1 { animation: waveExpand 2s ease-out infinite; }
.mic-wrapper.recording .wave-2 { animation: waveExpand 2s ease-out 0.5s infinite; }
.mic-wrapper.recording .wave-3 { animation: waveExpand 2s ease-out 1s infinite; }

@keyframes waveExpand {
  0%   { opacity: 0.7; transform: scale(1); }
  100% { opacity: 0;   transform: scale(1.225); }
}

.mic-ring {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  border: 2px solid color-mix(in oklch, var(--moii-accent) 50%, transparent);
  transition: all 0.3s;
}

.mic-wrapper.recording .mic-ring {
  border-color: var(--moii-accent);
  box-shadow: 0 0 12px color-mix(in oklch, var(--moii-accent) 45%, transparent);
}

.mic-wrapper.thinking .mic-ring {
  border-color: color-mix(in oklch, var(--moii-accent) 35%, transparent);
  animation: ringRotate 2s linear infinite;
}

@keyframes ringRotate {
  from { transform: rotate(0deg); border-top-color: var(--moii-accent); }
  to   { transform: rotate(360deg); border-top-color: var(--moii-accent); }
}

.mic-btn {
  width: 86px;
  height: 86px;
  border-radius: 50%;
  border: none;
  background: var(--moii-bg1);
  color: var(--moii-accent);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.25s;
  box-shadow:
    0 0 20px color-mix(in oklch, var(--moii-accent) 12%, transparent),
    inset 0 1px 0 rgba(255,255,255,0.06);
  position: relative;
  z-index: 1;
}

.mic-btn:hover {
  background: var(--moii-bg2);
  box-shadow:
    0 0 28px color-mix(in oklch, var(--moii-accent) 20%, transparent),
    inset 0 1px 0 rgba(255,255,255,0.08);
}

.mic-btn:active { transform: scale(0.97); }

.mic-btn.recording {
  background: var(--moii-bg2);
  color: var(--moii-text0);
  box-shadow:
    0 0 32px color-mix(in oklch, var(--moii-accent) 30%, transparent),
    inset 0 1px 0 rgba(255,255,255,0.1);
}

.mic-btn.thinking {
  color: var(--moii-text2);
  cursor: not-allowed;
}

/* ── 状态文字 ── */
.status-text {
  font-family: var(--moii-font-mono);
  font-size: 11px;
  font-weight: 400;
  letter-spacing: 0.08em;
  transition: color 0.3s;
  margin-top: -4px;
  flex-shrink: 0;
}

.status-text.idle   { color: var(--moii-text2); }
.status-text.active { color: var(--moii-accent); }
.status-text.error  { color: var(--moii-danger); font-size: 11px; }

/* ── 键盘切换按钮 ── */
.keyboard-btn {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  border: 1px solid var(--moii-line);
  background: var(--moii-bg2);
  color: var(--moii-text1);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.2s;
  margin-top: -4px;
  flex-shrink: 0;
}

.keyboard-btn:hover {
  background: var(--moii-bg3);
  color: var(--moii-text0);
  border-color: var(--moii-line-strong);
}

</style>
