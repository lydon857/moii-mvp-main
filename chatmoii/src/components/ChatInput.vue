<!--
  ChatInput.vue — 底部输入区

  包含三个子区域：
    1. 文字输入行（输入框 + 麦克风切换 + 发送按钮）
    2. 语音输入行（大麦克风按钮 + 切回文字按钮）
    3. 快捷操作栏（固定快捷指令按钮）

  Emits:
    send (content: string) — 用户提交消息时触发，携带文字内容
    voice-start            — 开始录音时通知父组件（可选用于显示系统消息）
    voice-end (duration)   — 录音结束时通知父组件，携带时长（秒）
-->
<script setup>
import { ref, computed, nextTick } from 'vue'
import { useRecorder } from '@/composables/useRecorder'

const props = defineProps({
  disabled: { type: Boolean, default: false },
})

const emit = defineEmits(['send', 'voice-start', 'voice-end', 'show-text-input'])

// ── 文字输入状态 ──────────────────────────────────────
const inputText   = ref('')
const inputRef    = ref(null)
const isComposing = ref(false)

// ── 语音状态 ─────────────────────────────────────────
const isVoiceMode = ref(false)
const isRecording = ref(false)
const recordError = ref('')

const recorder = useRecorder({
  onStart() {
    isRecording.value = true
    emit('voice-start')
  },
  onStop(duration, blob) {
    isRecording.value = false
    emit('voice-end', duration, blob)
  },
  onError(msg) {
    isRecording.value = false
    recordError.value = msg
  },
})

const canSend = computed(() => inputText.value.trim().length > 0 && !props.disabled)

// ── 文字发送 ─────────────────────────────────────────

function autoResize() {
  const el = inputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = el.scrollHeight + 'px'
}

function clearInput() {
  inputText.value = ''
  nextTick(() => autoResize())
  inputRef.value?.focus()
}

function send() {
  if (props.disabled) return
  const content = inputText.value.trim()
  if (!content) return
  emit('send', content)
  inputText.value = ''
  nextTick(() => autoResize())
}

function handleKeydown(e) {
  if (e.key === 'Enter' && !isComposing.value) {
    e.preventDefault()
    send()
  }
}

function quickAction(text) {
  if (props.disabled) return
  emit('send', text)
}

// ── 语音模式切换 ──────────────────────────────────────

function switchToVoice() {
  if (props.disabled) return
  isVoiceMode.value = true
}

function switchToText() {
  isVoiceMode.value = false
  if (isRecording.value) recorder.stop()
}

// ── 录音控制 ─────────────────────────────────────────

function toggleRecord() {
  if (props.disabled) return
  if (isRecording.value) {
    recorder.stop()
  } else {
    recordError.value = ''
    recorder.start()
  }
}
</script>

<template>
  <footer class="chat-footer">

    <!-- ── 文字输入模式 ── -->
    <div v-if="!isVoiceMode" class="input-row" :class="{ 'is-disabled': disabled }">
      <!-- 麦克风按钮：切换到语音模式 -->
      <button class="mic-btn" :disabled="disabled" @click="switchToVoice">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
          <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm-1-9c0-.55.45-1 1-1s1 .45 1 1v6c0 .55-.45 1-1 1s-1-.45-1-1V5zm6 6c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
        </svg>
      </button>

      <div class="input-box">
        <textarea
          ref="inputRef"
          v-model="inputText"
          :placeholder="disabled ? '正在回复中...' : '输入消息...'"
          :disabled="disabled"
          rows="1"
          @keydown="handleKeydown"
          @compositionstart="isComposing = true"
          @compositionend="isComposing = false"
          @input="autoResize"
        />
        <button v-if="inputText && !disabled" class="clear-btn" @click="clearInput">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
            <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
          </svg>
        </button>
      </div>

      <!-- 发送按钮：有内容时变紫色激活 -->
      <button class="send-btn" :class="{ active: canSend }" :disabled="disabled || !canSend" @click="send">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
          <path d="M4 12l1.41 1.41L11 7.83V20h2V7.83l5.58 5.59L20 12l-8-8-8 8z"/>
        </svg>
      </button>
    </div>

    <!-- ── 语音输入模式 ── -->
    <div v-else class="voice-input-row" :class="{ 'is-disabled': disabled }">
      <div class="voice-center">
        <!-- 大麦克风按钮：录音中变红并脉冲 -->
        <button
          class="big-mic-btn"
          :class="{ recording: isRecording }"
          :disabled="disabled"
          @click="toggleRecord"
        >
          <svg width="28" height="28" viewBox="0 0 24 24" fill="currentColor">
            <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm-1-9c0-.55.45-1 1-1s1 .45 1 1v6c0 .55-.45 1-1 1s-1-.45-1-1V5zm6 6c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
          </svg>
        </button>
        <span class="voice-hint">{{ isRecording ? '松开结束' : '点击说话' }}</span>
      </div>

      <!-- 录音错误提示 -->
      <span v-if="recordError" class="record-error">{{ recordError }}</span>

      <!-- 切回键盘按钮：通知 Qt 弹出文字输入窗口 -->
      <button class="keyboard-btn" @click="emit('show-text-input')">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
          <path d="M20 5H4c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm-9 3h2v2h-2V8zm0 3h2v2h-2v-2zM8 8h2v2H8V8zm0 3h2v2H8v-2zm-1 5H5v-2h2v2zm10 0H7v-2h10v2zm0-3h-2v-2h2v2zm0-3h-2V8h2v2zm-3 3h-2v-2h2v2zm0-3h-2V8h2v2z"/>
        </svg>
      </button>
    </div>

    <!-- ── 快捷操作栏 ── -->
    <div class="quick-actions" :class="{ 'is-disabled': disabled }">
      <button class="quick-btn" :disabled="disabled" @click="quickAction('锁屏')">
        <span class="quick-icon">🔒</span><span>锁屏</span>
      </button>
      <button class="quick-btn" :disabled="disabled" @click="quickAction('充值')">
        <span class="quick-icon">⚡</span><span>充值</span>
      </button>
      <button class="quick-btn" :disabled="disabled" @click="quickAction('启动游戏')">
        <span class="quick-icon">🎮</span><span>游戏</span>
      </button>
      <button class="quick-btn" :disabled="disabled" @click="quickAction('点餐')">
        <span class="quick-icon">🍜</span><span>点餐</span>
      </button>
      <button class="quick-btn" :disabled="disabled" @click="quickAction('查询状态')">
        <span class="quick-icon">📊</span><span>状态</span>
      </button>
    </div>
  </footer>
</template>

<style scoped>
.chat-footer {
  border-top: 1px solid #f0f0f0;
  background: #fff;
  flex-shrink: 0;
  padding-bottom: 2px;
}

/* ── 文字输入行 ── */
.input-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  padding: 10px 12px;
}

.mic-btn {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  border: 1.5px solid #e0e0e0;
  background: #fff;
  color: #888;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.15s;
}

.mic-btn:hover {
  border-color: #6c63ff;
  color: #6c63ff;
}

/* 外层容器：border 在这里，内部 flex 排列 */
.input-box {
  flex: 1;
  display: flex;
  align-items: flex-end;
  gap: 8px;
  border: 1.5px solid #ebebeb;
  border-radius: 18px;
  background: #fafafa;
  padding: 9px 12px;
  transition: border-color 0.2s, background 0.2s;
}

.input-box:focus-within {
  border-color: #6c63ff;
  background: #fff;
}

textarea {
  flex: 1;
  border: none;
  outline: none;
  background: transparent;
  font-size: 14px;
  color: #333;
  font-family: inherit;
  resize: none;
  line-height: 1.5;
  max-height: 120px;
  overflow-y: auto;
  padding: 0;
}

textarea::placeholder { color: #bbb; }

.clear-btn {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: none;
  background: #ccc;
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  padding: 0;
  flex-shrink: 0;
  align-self: center;
  transition: background 0.15s;
}

.clear-btn:hover { background: #999; }

.send-btn {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  border: none;
  background: #e0e0e0;
  color: #aaa;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: all 0.15s;
}

.send-btn.active { background: #6c63ff; color: #fff; }
.send-btn.active:hover { background: #5a52e0; transform: scale(1.05); }

/* ── 语音输入行 ── */
.voice-input-row {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 14px 16px 10px;
  position: relative;
  min-height: 70px;
}

.voice-center {
  display: flex;
  align-items: center;
  gap: 14px;
}

.big-mic-btn {
  width: 56px;
  height: 56px;
  border-radius: 50%;
  border: none;
  background: #6c63ff;
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  box-shadow: 0 4px 16px rgba(108, 99, 255, 0.4);
  transition: all 0.2s;
  flex-shrink: 0;
}

.big-mic-btn:hover { background: #5a52e0; transform: scale(1.06); }

/* 录音中：红色 + 脉冲动画 */
.big-mic-btn.recording {
  background: #e53935;
  box-shadow: 0 4px 20px rgba(229, 57, 53, 0.45);
  animation: recordPulse 1s infinite;
}

@keyframes recordPulse {
  0%, 100% { box-shadow: 0 4px 20px rgba(229, 57, 53, 0.45); }
  50%       { box-shadow: 0 4px 32px rgba(229, 57, 53, 0.7), 0 0 0 8px rgba(229, 57, 53, 0.15); }
}

.voice-hint {
  font-size: 14px;
  color: #555;
  font-weight: 500;
}

.keyboard-btn {
  position: absolute;
  left: 16px;
  width: 40px;
  height: 40px;
  border-radius: 10px;
  border: 1.5px solid #e8e8e8;
  background: #f8f8f8;
  color: #888;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.15s;
}

.record-error {
  position: absolute;
  bottom: -20px;
  font-size: 11px;
  color: #e53935;
}

.keyboard-btn:hover {
  border-color: #6c63ff;
  color: #6c63ff;
  background: #f5f4ff;
}

/* ── 快捷操作栏 ── */
.quick-actions {
  display: flex;
  align-items: center;
  justify-content: space-around;
  padding: 6px 8px 10px;
  border-top: 1px solid #f5f5f5;
}

.quick-btn {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  padding: 6px 10px;
  border: none;
  background: none;
  cursor: pointer;
  border-radius: 10px;
  transition: background 0.15s;
  color: #555;
  min-width: 52px;
}

.quick-btn:hover { background: #f5f4ff; color: #6c63ff; }

.quick-icon { font-size: 18px; line-height: 1; }

.quick-btn span:last-child {
  font-size: 11px;
  font-weight: 500;
  color: #666;
}

.quick-btn:hover span:last-child { color: #6c63ff; }

/* ── 流式加载中：整体禁用状态 ── */
.is-disabled {
  opacity: 0.5;
  pointer-events: none;
}

.is-disabled textarea {
  cursor: not-allowed;
}
</style>
