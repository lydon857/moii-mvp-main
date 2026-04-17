<!--
  TextInputPanel.vue — 文字输入面板（键盘模式）

  Emits:
    send (content: string) — 发送文字
    switch-to-voice        — 切回语音模式
-->
<script setup>
import { ref, computed, nextTick } from 'vue'

const props = defineProps({
  disabled: { type: Boolean, default: false },
})

const emit = defineEmits(['send', 'switch-to-voice'])

const inputText = ref('')
const inputRef  = ref(null)
const isComposing = ref(false)

const canSend = computed(() => inputText.value.trim().length > 0 && !props.disabled)

function autoResize() {
  const el = inputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = el.scrollHeight + 'px'
}

function send() {
  const content = inputText.value.trim()
  if (!content || props.disabled) return
  emit('send', content)
  inputText.value = ''
  nextTick(() => autoResize())
}

function handleKeydown(e) {
  if (e.key === 'Enter' && !isComposing.value && !e.shiftKey) {
    e.preventDefault()
    send()
  }
}
</script>

<template>
  <div class="text-panel">

    <!-- 顶部：麦克风切回按钮 + 提示 -->
    <div class="panel-top">
      <button class="mic-toggle-btn" @click="emit('switch-to-voice')">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
          <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm-1-9c0-.55.45-1 1-1s1 .45 1 1v6c0 .55-.45 1-1 1s-1-.45-1-1V5zm6 6c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
        </svg>
      </button>
      <span class="panel-hint">{{ disabled ? '处理中...' : '输入你想说的话' }}</span>
    </div>

    <!-- 输入行 -->
    <div class="input-row">
      <div class="input-box" :class="{ focused: true }">
        <textarea
          ref="inputRef"
          v-model="inputText"
          :placeholder="disabled ? '正在处理...' : '说点什么...'"
          :disabled="disabled"
          rows="1"
          @keydown="handleKeydown"
          @compositionstart="isComposing = true"
          @compositionend="isComposing = false"
          @input="autoResize"
        />
      </div>

      <button
        class="send-btn"
        :class="{ active: canSend }"
        :disabled="!canSend"
        @click="send"
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
          <path d="M4 12l1.41 1.41L11 7.83V20h2V7.83l5.58 5.59L20 12l-8-8-8 8z"/>
        </svg>
      </button>
    </div>

  </div>
</template>

<style scoped>
.text-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  width: 100%;
  height: 100%;
  padding: 24px 20px 40px;
  gap: 16px;
}

/* ── 顶部 ── */
.panel-top {
  display: flex;
  align-items: center;
  gap: 12px;
}

.mic-toggle-btn {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  border: none;
  background: rgba(108, 99, 255, 0.25);
  color: #7c6dff;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.2s;
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
}

.mic-toggle-btn:hover {
  background: rgba(108, 99, 255, 0.45);
}

.panel-hint {
  font-size: 15px;
  color: rgba(200, 195, 230, 0.75);
  letter-spacing: 0.5px;
}

/* ── 输入行 ── */
.input-row {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  width: 100%;
  max-width: 480px;
}

.input-box {
  flex: 1;
  background: rgba(25, 20, 55, 0.85);
  border: 1.5px solid rgba(108, 99, 255, 0.4);
  border-radius: 20px;
  padding: 12px 16px;
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  transition: border-color 0.2s;
}

.input-box:focus-within {
  border-color: rgba(124, 109, 255, 0.8);
}

textarea {
  width: 100%;
  border: none;
  outline: none;
  background: transparent;
  font-size: 16px;
  color: rgba(230, 225, 255, 0.95);
  font-family: inherit;
  resize: none;
  line-height: 1.5;
  max-height: 120px;
  overflow-y: auto;
  padding: 0;
}

textarea::placeholder {
  color: rgba(180, 175, 220, 0.4);
}

.send-btn {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  border: none;
  background: rgba(60, 55, 80, 0.8);
  color: rgba(150, 145, 180, 0.6);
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
  box-shadow: 0 4px 16px rgba(108, 99, 255, 0.4);
}

.send-btn.active:hover {
  background: #7c6dff;
  transform: scale(1.05);
}
</style>
