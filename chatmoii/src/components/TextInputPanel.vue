<!--
  TextInputPanel.vue — 指令输入面板 (/chat)
-->
<script setup>
import { ref, nextTick, onUnmounted } from 'vue'
import { useQtBridge } from '@/composables/useQtBridge'
import { streamChat, transcribeAudio } from '@/api/langgraph'
import { useRecorder, platform } from '@/composables/useRecorder'
import { config } from '@/config/endpoints'

const { sendDataToQt, computerName, transcribeViaQt } = useQtBridge()

// ── 输入 ───────────────────────────────────────────────
const inputText = ref('')
const inputRef  = ref(null)

// ── 录音状态 ───────────────────────────────────────────
const isRecording     = ref(false)
const isTranscribing  = ref(false)
const recordError     = ref('')

const recorder = useRecorder({
  onStart() {
    isRecording.value = true
    recordError.value = ''
  },
  async onStop(duration, blob, pcmBase64) {
    isRecording.value    = false
    isTranscribing.value = true
    try {
      let text = ''
      if (config.asrMode === 1 && platform === 'qt' && pcmBase64) {
        // 本地 sherpa-onnx ASR
        text = (await transcribeViaQt(pcmBase64) || '').trim()
      } else {
        // 云端 ASR
        const result = await transcribeAudio(blob)
        text = result?.text?.trim() || result?.transcript?.trim() || ''
      }
      if (text) {
        inputText.value = text
        await nextTick()
        send()
      } else {
        recordError.value = '未识别到语音，请重试'
      }
    } catch (err) {
      console.error('[transcribeAudio]', err)
      recordError.value = '语音识别失败，请重试'
    } finally {
      isTranscribing.value = false
    }
  },
  onError(msg) {
    isRecording.value = false
    recordError.value = msg
  },
}, { getAsrMode: () => config.asrMode })

function toggleRecord() {
  if (isRecording.value) {
    recorder.stop()
  } else {
    recordError.value = ''
    recorder.start()
  }
}

onUnmounted(() => {
  if (isRecording.value) recorder.stop()
})

// ── 消息列表 ──────────────────────────────────────────
const messages = ref([])          // { role: 'user'|'assistant', content: string, loading?: bool }
const listRef  = ref(null)
const conversationId = ref('')
const isStreaming = ref(false)

// ── 快捷指令 ───────────────────────────────────────────
const quickActions = [
  { icon: '🎮', label: '开CS2' },
  { icon: '🎬', label: '看电影' },
  { icon: '🌐', label: '搜攻略' },
  { icon: '🍜', label: '点外卖' },
  { icon: '💰', label: '查余额' },
  { icon: '🔒', label: '锁屏' },
]
const activeAction = ref(null)

// ── 滚动到底部 ────────────────────────────────────────
function scrollToBottom() {
  nextTick(() => {
    if (listRef.value) {
      listRef.value.scrollTop = listRef.value.scrollHeight
    }
  })
}

// ── 操作 ───────────────────────────────────────────────
function selectAction(item) {
  activeAction.value = item.label === activeAction.value ? null : item.label
  sendDataToQt({ type: 1, data: { action: item.label } })
}

async function send() {
  const content = inputText.value.trim()
  if (!content || isStreaming.value) return

  inputText.value = ''
  isStreaming.value = true

  // 追加用户消息
  messages.value.push({ role: 'user', content })
  scrollToBottom()

  // 追加一条空的 assistant 消息（流式填充）
  const assistantMsg = { role: 'assistant', content: '', loading: true }
  messages.value.push(assistantMsg)
  scrollToBottom()

  await streamChat({
    query: content,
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

function handleKeydown(e) {
  if (e.key === 'Enter') {
    e.preventDefault()
    send()
  }
}

function close() {
  sendDataToQt({ type: 2, data: { status: 'voice' } })
}
</script>

<template>
  <div class="wrapper">
    <div class="panel">

      <!-- ── 顶部栏：左侧电脑名 ── -->
      <div class="top-bar">
        <span v-if="computerName" class="device-name">
          <svg width="11" height="11" viewBox="0 0 24 24" fill="currentColor" style="opacity:0.55;flex-shrink:0">
            <path d="M20 3H4c-1.1 0-2 .9-2 2v11c0 1.1.9 2 2 2h6v2H8v2h8v-2h-2v-2h6c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm0 13H4V5h16v11z"/>
          </svg>
          {{ computerName }}
        </span>
      </div>

      <!-- ── 消息列表 ── -->
      <div class="msg-list" ref="listRef">
        <div
          v-for="(msg, i) in messages"
          :key="i"
          class="msg-item"
          :class="msg.role"
        >
          <!-- 用户消息 -->
          <template v-if="msg.role === 'user'">
            <div class="msg-bubble user-bubble">{{ msg.content }}</div>
          </template>

          <!-- AI 消息 -->
          <template v-else>
            <div class="msg-avatar">M</div>
            <div class="msg-bubble ai-bubble" :class="{ error: msg.error }">
              <span v-if="msg.content">{{ msg.content }}</span>
              <span v-if="msg.loading" class="cursor-blink">▋</span>
            </div>
          </template>
        </div>
      </div>

      <!-- ── 输入行 ── -->
      <div class="input-row">
        <span class="cmd-icon">⌘</span>

        <input
          ref="inputRef"
          v-model="inputText"
          class="cmd-input"
          placeholder="告诉 MOII 你想做什么..."
          :disabled="isStreaming"
          @keydown="handleKeydown"
          autofocus
        />

        <!-- 麦克风按钮 -->
        <button
          class="mic-btn"
          :class="{ recording: isRecording, transcribing: isTranscribing }"
          :disabled="isStreaming || isTranscribing"
          :title="isRecording ? '点击停止录音' : '点击开始录音'"
          @click="toggleRecord"
        >
          <!-- 转写中：旋转加载圈 -->
          <svg v-if="isTranscribing" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" class="spin">
            <circle cx="12" cy="12" r="10" stroke-opacity="0.25"/>
            <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
          </svg>
          <!-- 录音中：停止方块 -->
          <svg v-else-if="isRecording" width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
            <rect x="6" y="6" width="12" height="12" rx="2"/>
          </svg>
          <!-- 默认：麦克风图标 -->
          <svg v-else width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
            <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm-1-9c0-.55.45-1 1-1s1 .45 1 1v6c0 .55-.45 1-1 1s-1-.45-1-1V5zm6 6c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
          </svg>
        </button>

        <!-- 录音错误提示 -->
        <span v-if="recordError" class="record-error">{{ recordError }}</span>

        <!-- 关闭按钮 -->
        <button class="esc-btn" :disabled="isStreaming" @click="close">Esc 关闭</button>
      </div>

      <!-- ── 分隔线 ── -->
      <div class="divider"></div>

      <!-- ── 快捷指令 ── -->
      <div class="actions">
        <button
          v-for="item in quickActions"
          :key="item.label"
          class="action-btn"
          :class="{ active: activeAction === item.label }"
          :disabled="isStreaming"
          @click="selectAction(item)"
        >
          <span class="action-icon">{{ item.icon }}</span>
          <span class="action-label">{{ item.label }}</span>
        </button>
      </div>

    </div>
  </div>
</template>

<style scoped>
/* 整体撑满 Qt 窗口高度 */
.wrapper {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
}

/* 主卡片撑满高度 */
.panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  background: rgba(13, 11, 30, 0.96);
  border-radius: 16px;
  overflow: hidden;
}

/* ── 顶部栏 ── */
.top-bar {
  display: flex;
  align-items: center;
  padding: 10px 20px 0;
  flex-shrink: 0;
}

.device-name {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  font-weight: 500;
  color: rgba(160, 155, 200, 0.6);
  letter-spacing: 0.3px;
  user-select: none;
}

/* ── 消息列表 ── */
.msg-list {
  flex: 1;
  overflow-y: auto;
  padding: 16px 20px 8px;
  display: flex;
  flex-direction: column;
  gap: 12px;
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

.msg-item.user {
  justify-content: flex-end;
}

.msg-item.assistant {
  justify-content: flex-start;
}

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

/* ── 输入行 ── */
.input-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 18px 20px;
  flex-shrink: 0;
}

.cmd-icon {
  font-size: 22px;
  color: #7c6dff;
  flex-shrink: 0;
  line-height: 1;
}

.cmd-input {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  font-size: 18px;
  color: rgba(220, 215, 255, 0.85);
  font-family: inherit;
  caret-color: #7c6dff;
}

.cmd-input:disabled {
  opacity: 0.5;
}

.cmd-input::placeholder {
  color: rgba(180, 175, 220, 0.35);
}

/* 麦克风圆形按钮 */
.mic-btn {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  border: 2px solid rgba(108, 99, 255, 0.55);
  background: rgba(108, 99, 255, 0.12);
  color: #7c6dff;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.2s;
}

.mic-btn:hover {
  background: rgba(108, 99, 255, 0.25);
  border-color: #7c6dff;
}

/* 麦克风录音状态 */
.mic-btn.recording {
  background: rgba(255, 70, 70, 0.18);
  border-color: rgba(255, 70, 70, 0.7);
  color: #ff4646;
  animation: pulse-ring 1.2s ease-out infinite;
}

.mic-btn.transcribing {
  background: rgba(108, 99, 255, 0.2);
  border-color: rgba(108, 99, 255, 0.6);
  color: #7c6dff;
}

@keyframes pulse-ring {
  0%   { box-shadow: 0 0 0 0   rgba(255, 70, 70, 0.35); }
  70%  { box-shadow: 0 0 0 8px rgba(255, 70, 70, 0);    }
  100% { box-shadow: 0 0 0 0   rgba(255, 70, 70, 0);    }
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.spin {
  animation: spin 0.8s linear infinite;
}

.record-error {
  font-size: 12px;
  color: rgba(255, 100, 100, 0.85);
  white-space: nowrap;
  flex-shrink: 0;
}

/* Esc 关闭胶囊 */
.esc-btn {
  padding: 7px 14px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(255, 255, 255, 0.04);
  color: rgba(200, 195, 230, 0.6);
  font-size: 13px;
  font-family: inherit;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.2s;
  white-space: nowrap;
}

.esc-btn:hover {
  background: rgba(255, 255, 255, 0.08);
  color: rgba(220, 215, 255, 0.85);
}

/* ── 分隔线 ── */
.divider {
  height: 1px;
  background: rgba(255, 255, 255, 0.06);
  margin: 0 20px;
  flex-shrink: 0;
}

/* ── 快捷指令区 ── */
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 16px 20px;
  flex-shrink: 0;
}

.action-btn {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 10px 18px;
  border-radius: 10px;
  border: 1px solid rgba(255, 255, 255, 0.07);
  background: rgba(255, 255, 255, 0.04);
  color: rgba(210, 205, 240, 0.8);
  font-size: 15px;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.18s;
}

.action-btn:hover {
  background: rgba(108, 99, 255, 0.12);
  border-color: rgba(108, 99, 255, 0.25);
  color: rgba(220, 215, 255, 0.95);
}

.action-btn.active {
  background: rgba(108, 99, 255, 0.22);
  border-color: rgba(108, 99, 255, 0.5);
  color: #fff;
}

.action-icon {
  font-size: 17px;
  line-height: 1;
}

.action-label {
  font-weight: 500;
}

/* ── 流式锁定状态 ── */
button:disabled {
  opacity: 0.35;
  cursor: not-allowed;
  pointer-events: none;
}
</style>
