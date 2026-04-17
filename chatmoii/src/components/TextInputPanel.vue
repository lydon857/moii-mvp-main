<!--
  TextInputPanel.vue — 文字聊天页 (/chat)
  完整对话界面：消息列表 + 底部输入框 + 返回语音按钮
-->
<script setup>
import { ref, computed, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { useQtBridge } from '@/composables/useQtBridge'
import { streamChat } from '@/api/langgraph.js'

const router = useRouter()
const { sendDataToQt } = useQtBridge()

// ── 消息 & 状态 ────────────────────────────────────────
const messages = ref([])
const isStreaming = ref(false)
const conversationId = ref('')

// ── 输入 ───────────────────────────────────────────────
const inputText = ref('')
const inputRef = ref(null)
const isComposing = ref(false)
const messagesEl = ref(null)

const canSend = computed(() => inputText.value.trim().length > 0 && !isStreaming.value)

function formatTime(d) {
  return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}

function autoResize() {
  const el = inputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = el.scrollHeight + 'px'
}

async function scrollToBottom() {
  await nextTick()
  if (messagesEl.value) messagesEl.value.scrollTop = messagesEl.value.scrollHeight
}

// ── 发送消息 ───────────────────────────────────────────
async function send() {
  const content = inputText.value.trim()
  if (!content || isStreaming.value) return

  sendDataToQt(content)

  messages.value.push({ id: Date.now(), role: 'user', content, time: formatTime(new Date()) })
  inputText.value = ''
  nextTick(() => autoResize())
  scrollToBottom()

  const aiId = Date.now() + 1
  messages.value.push({ id: aiId, role: 'ai', content: '', time: formatTime(new Date()) })
  isStreaming.value = true
  scrollToBottom()

  await streamChat({
    query: content,
    conversationId: conversationId.value,
    siteId: '5009992233',
    paperId: 'card_5009992233_001',
    inputModality: 'text',
    onChunk(answer, cid) {
      if (cid) conversationId.value = cid
      const msg = messages.value.find(m => m.id === aiId)
      if (msg) msg.content += answer
      scrollToBottom()
    },
    onEnd() { isStreaming.value = false },
    onError(err) {
      isStreaming.value = false
      const msg = messages.value.find(m => m.id === aiId)
      if (msg) msg.content = `请求失败: ${err.message}`
    },
  })
}

function handleKeydown(e) {
  if (e.key === 'Enter' && !isComposing.value && !e.shiftKey) {
    e.preventDefault()
    send()
  }
}

// ── 返回语音页 ─────────────────────────────────────────
function goToVoice() {
  sendDataToQt({ type: 2, data: { status: 'voice' } })
  router.push('/')
}
</script>

<template>
  <div class="chat-page">

    <!-- 顶部栏 -->
    <header class="chat-header">
      <button class="back-btn" @click="goToVoice">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
          <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm-1-9c0-.55.45-1 1-1s1 .45 1 1v6c0 .55-.45 1-1 1s-1-.45-1-1V5zm6 6c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
        </svg>
      </button>
      <span class="header-title">文字对话</span>
    </header>

    <!-- 消息列表 -->
    <main class="messages" ref="messagesEl">
      <div v-if="messages.length === 0" class="empty-hint">
        说点什么吧...
      </div>

      <div
        v-for="msg in messages"
        :key="msg.id"
        class="msg-row"
        :class="msg.role"
      >
        <!-- AI 消息 -->
        <template v-if="msg.role === 'ai'">
          <div class="bubble ai-bubble">
            <span v-if="!msg.content" class="typing">···</span>
            <span v-else>{{ msg.content }}</span>
          </div>
          <span class="msg-time">{{ msg.time }}</span>
        </template>

        <!-- 用户消息 -->
        <template v-else>
          <span class="msg-time">{{ msg.time }}</span>
          <div class="bubble user-bubble">{{ msg.content }}</div>
        </template>
      </div>
    </main>

    <!-- 底部输入 -->
    <footer class="input-bar">
      <div class="input-box" :class="{ disabled: isStreaming }">
        <textarea
          ref="inputRef"
          v-model="inputText"
          :placeholder="isStreaming ? '正在回复...' : '输入消息...'"
          :disabled="isStreaming"
          rows="1"
          @keydown="handleKeydown"
          @compositionstart="isComposing = true"
          @compositionend="isComposing = false"
          @input="autoResize"
        />
      </div>
      <button class="send-btn" :class="{ active: canSend }" :disabled="!canSend" @click="send">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
          <path d="M4 12l1.41 1.41L11 7.83V20h2V7.83l5.58 5.59L20 12l-8-8-8 8z"/>
        </svg>
      </button>
    </footer>

  </div>
</template>

<style scoped>
.chat-page {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100dvh;
  background: #0F0E14;
}

/* ── 顶部栏 ── */
.chat-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  flex-shrink: 0;
}

.back-btn {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  border: 1px solid rgba(108, 99, 255, 0.3);
  background: rgba(108, 99, 255, 0.1);
  color: #7c6dff;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.2s;
}

.back-btn:hover {
  background: rgba(108, 99, 255, 0.25);
}

.header-title {
  font-size: 14px;
  font-weight: 600;
  color: rgba(220, 215, 255, 0.85);
}

/* ── 消息列表 ── */
.messages {
  flex: 1;
  overflow-y: auto;
  padding: 14px 12px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  scroll-behavior: smooth;
}

.messages::-webkit-scrollbar { width: 3px; }
.messages::-webkit-scrollbar-thumb {
  background: rgba(108, 99, 255, 0.3);
  border-radius: 2px;
}

.empty-hint {
  text-align: center;
  color: rgba(180, 175, 210, 0.3);
  font-size: 13px;
  margin-top: 40px;
}

.msg-row {
  display: flex;
  align-items: flex-end;
  gap: 6px;
  animation: fadeUp 0.2s ease;
}

.msg-row.user { justify-content: flex-end; }
.msg-row.ai   { justify-content: flex-start; }

@keyframes fadeUp {
  from { opacity: 0; transform: translateY(6px); }
  to   { opacity: 1; transform: translateY(0); }
}

.bubble {
  max-width: 75%;
  font-size: 14px;
  line-height: 1.6;
  padding: 9px 14px;
  border-radius: 16px;
  word-break: break-all;
}

.ai-bubble {
  background: rgba(30, 25, 60, 0.9);
  color: rgba(220, 215, 255, 0.92);
  border: 1px solid rgba(108, 99, 255, 0.15);
  border-bottom-left-radius: 4px;
}

.user-bubble {
  background: #6c63ff;
  color: #fff;
  border-bottom-right-radius: 4px;
}

.typing {
  color: rgba(124, 109, 255, 0.6);
  letter-spacing: 3px;
}

.msg-time {
  font-size: 10px;
  color: rgba(180, 175, 210, 0.35);
  flex-shrink: 0;
  white-space: nowrap;
  padding-bottom: 2px;
}

/* ── 底部输入 ── */
.input-bar {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  padding: 10px 12px 16px;
  border-top: 1px solid rgba(255, 255, 255, 0.06);
  flex-shrink: 0;
}

.input-box {
  flex: 1;
  background: rgba(25, 20, 55, 0.85);
  border: 1.5px solid rgba(108, 99, 255, 0.3);
  border-radius: 18px;
  padding: 10px 14px;
  transition: border-color 0.2s;
}

.input-box:focus-within {
  border-color: rgba(124, 109, 255, 0.7);
}

.input-box.disabled {
  opacity: 0.5;
}

textarea {
  width: 100%;
  border: none;
  outline: none;
  background: transparent;
  font-size: 14px;
  color: rgba(225, 220, 255, 0.95);
  font-family: inherit;
  resize: none;
  line-height: 1.5;
  max-height: 100px;
  overflow-y: auto;
  padding: 0;
}

textarea::placeholder { color: rgba(180, 175, 220, 0.35); }

.send-btn {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: none;
  background: rgba(60, 55, 80, 0.8);
  color: rgba(150, 145, 180, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.2s;
}

.send-btn.active {
  background: #6c63ff;
  color: #fff;
  box-shadow: 0 4px 14px rgba(108, 99, 255, 0.4);
}

.send-btn.active:hover {
  background: #7c6dff;
}
</style>
