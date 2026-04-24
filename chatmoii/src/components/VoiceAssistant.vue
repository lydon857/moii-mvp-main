<!--
  VoiceAssistant.vue — 语音助手主界面

  状态：
    idle      — 待机，显示大麦克风按钮
    recording — 正在录音，麦克风按钮带光晕脉冲动画
    thinking  — 处理中（录音结束到 AI 回复完成）
-->
<script setup>
import { ref, computed, watch, nextTick } from 'vue'
import { useRecorder } from '@/composables/useRecorder'
import { useQtBridge } from '@/composables/useQtBridge'
import { transcribeAudio, streamChat } from '@/api/langgraph'

const { sendDataToQt, asrTexts, asrPartial } = useQtBridge()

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

// ASR 中间结果 → 实时更新同一条气泡（不新增）
watch(asrPartial, (text) => {
  if (!text) return
  const last = messages.value[messages.value.length - 1]
  if (last && last.role === 'asr-partial') {
    last.content = text
  } else {
    messages.value.push({ role: 'asr-partial', content: text })
  }
  scrollToBottom()
})

// ASR 最终结果 → 替换中间气泡为确定文本
watch(asrTexts, (list) => {
  if (!list.length) return
  const text = list[list.length - 1]
  // 把最后一条 asr-partial 替换为 asr 最终结果
  const lastIdx = messages.value.length - 1
  if (lastIdx >= 0 && messages.value[lastIdx].role === 'asr-partial') {
    messages.value[lastIdx] = { role: 'asr', content: text }
  } else {
    messages.value.push({ role: 'asr', content: text })
  }
  scrollToBottom()
}, { deep: true })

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

    if (!query.trim()) {
      isThinking.value = false
      return
    }

    // ── 2. 展示用户消息 ───────────────────────────────
    messages.value.push({ role: 'user', content: query })
    scrollToBottom()

    // ── 3. 流式发送 ──────────────────────────────────
    const assistantMsg = { role: 'assistant', content: '', loading: true }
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
        <template v-if="msg.role === 'asr-partial'">
          <div class="msg-bubble asr-bubble partial">🎙 {{ msg.content }}</div>
        </template>
        <template v-else-if="msg.role === 'asr'">
          <div class="msg-bubble asr-bubble">🎙 {{ msg.content }}</div>
        </template>
        <template v-else-if="msg.role === 'user'">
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
}

/* ── 顶部状态胶囊 ── */
.status-pill {
  display: flex;
  align-items: center;
  gap: 6px;
  background: rgba(25, 20, 55, 0.82);
  border: 1px solid rgba(108, 99, 255, 0.35);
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
  background: rgba(108, 99, 255, 0.5);
  flex-shrink: 0;
  transition: background 0.3s;
}

.pill-dot.active {
  background: #7c6dff;
  box-shadow: 0 0 6px rgba(124, 109, 255, 0.8);
}

.pill-text {
  font-size: 13px;
  font-weight: 500;
  color: rgba(220, 215, 255, 0.9);
  letter-spacing: 0.3px;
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
  gap: 12px;
  padding: 0 4px;
  scrollbar-width: thin;
  scrollbar-color: rgba(108, 99, 255, 0.3) transparent;
}

.msg-list::-webkit-scrollbar {
  width: 4px;
}

.msg-list::-webkit-scrollbar-thumb {
  background: rgba(108, 99, 255, 0.3);
  border-radius: 2px;
}

.msg-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.msg-item.user      { justify-content: flex-end; }
.msg-item.assistant { justify-content: flex-start; }

.msg-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: linear-gradient(135deg, #7c6dff, #5b4de0);
  color: #fff;
  font-size: 13px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 2px;
}

.msg-bubble {
  max-width: 72%;
  padding: 10px 14px;
  border-radius: 12px;
  font-size: 14px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.user-bubble {
  background: rgba(108, 99, 255, 0.22);
  border: 1px solid rgba(108, 99, 255, 0.35);
  color: rgba(220, 215, 255, 0.92);
  border-bottom-right-radius: 4px;
}

.ai-bubble {
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.08);
  color: rgba(210, 205, 240, 0.88);
  border-bottom-left-radius: 4px;
}

.ai-bubble.error {
  border-color: rgba(255, 90, 90, 0.3);
  color: rgba(255, 140, 140, 0.85);
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50%       { opacity: 0; }
}

.cursor-blink {
  display: inline-block;
  animation: blink 0.8s step-start infinite;
  color: #7c6dff;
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
  border: 1.5px solid rgba(108, 99, 255, 0.5);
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
  border: 2px solid rgba(108, 99, 255, 0.6);
  transition: all 0.3s;
}

.mic-wrapper.recording .mic-ring {
  border-color: #7c6dff;
  box-shadow: 0 0 12px rgba(124, 109, 255, 0.45);
}

.mic-wrapper.thinking .mic-ring {
  border-color: rgba(108, 99, 255, 0.4);
  animation: ringRotate 2s linear infinite;
}

@keyframes ringRotate {
  from { transform: rotate(0deg); border-top-color: #7c6dff; }
  to   { transform: rotate(360deg); border-top-color: #7c6dff; }
}

.mic-btn {
  width: 86px;
  height: 86px;
  border-radius: 50%;
  border: none;
  background: rgba(35, 28, 75, 0.92);
  color: #7c6dff;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.25s;
  box-shadow:
    0 0 20px rgba(108, 99, 255, 0.15),
    inset 0 1px 0 rgba(255,255,255,0.06);
  position: relative;
  z-index: 1;
}

.mic-btn:hover {
  background: rgba(45, 38, 90, 0.95);
  box-shadow:
    0 0 28px rgba(108, 99, 255, 0.25),
    inset 0 1px 0 rgba(255,255,255,0.08);
}

.mic-btn:active { transform: scale(0.97); }

.mic-btn.recording {
  background: rgba(40, 32, 88, 0.95);
  color: #fff;
  box-shadow:
    0 0 32px rgba(124, 109, 255, 0.35),
    inset 0 1px 0 rgba(255,255,255,0.1);
}

.mic-btn.thinking {
  color: rgba(124, 109, 255, 0.5);
  cursor: not-allowed;
}

/* ── 状态文字 ── */
.status-text {
  font-size: 12px;
  font-weight: 400;
  letter-spacing: 0.5px;
  transition: color 0.3s;
  margin-top: -4px;
  flex-shrink: 0;
}

.status-text.idle   { color: rgba(180, 175, 210, 0.7); }
.status-text.active { color: #7c6dff; }
.status-text.error  { color: #e57373; font-size: 11px; }

/* ── 键盘切换按钮 ── */
.keyboard-btn {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  border: none;
  background: rgba(55, 55, 65, 0.75);
  color: rgba(180, 175, 200, 0.8);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  transition: all 0.2s;
  margin-top: -4px;
  flex-shrink: 0;
}

.keyboard-btn:hover {
  background: rgba(75, 70, 100, 0.85);
  color: #fff;
}

/* ── ASR 实时识别气泡 ── */
.asr-bubble {
  max-width: 80%;
  align-self: center;
  background: rgba(108, 99, 255, 0.08);
  border: 1px dashed rgba(108, 99, 255, 0.3);
  color: rgba(180, 175, 220, 0.6);
  font-size: 12px;
  padding: 6px 12px;
  border-radius: 10px;
  font-style: italic;
}

.asr-bubble.partial {
  opacity: 0.6;
  border-style: dotted;
}
</style>
