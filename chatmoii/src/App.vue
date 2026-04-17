<!--
  App.vue — 根组件

  界面模式：
    voice — 语音助手主界面（默认）
    text  — 文字输入面板

  职责：
    - 管理 mode 切换
    - 处理语音录音结束后的转写 + 发送
    - 通过 Qt Bridge 将内容发送给 Qt 侧
    - 不含消息历史 UI（消息展示由 Qt 侧负责）
-->
<script setup>
import { ref, onMounted } from 'vue'
import VoiceAssistant from './components/VoiceAssistant.vue'
import TextInputPanel from './components/TextInputPanel.vue'
import { streamChat, transcribeAudio } from './api/langgraph.js'

// ── 界面模式 ─────────────────────────────────────────
const mode = ref('voice') // 'voice' | 'text'

// ── 处理状态 ─────────────────────────────────────────
const isThinking = ref(false)

// ── Qt Bridge ────────────────────────────────────────
const qtBridge = ref(null)

onMounted(() => {
  if (typeof QWebChannel !== 'undefined' && typeof qt !== 'undefined') {
    new QWebChannel(qt.webChannelTransport, (channel) => {
      qtBridge.value = channel.objects.bridge
      console.log('[Qt Bridge] 初始化成功')
    })
  } else {
    console.log('[Qt Bridge] 非 Qt 环境，跳过初始化')
  }
})

function sendDataToQt(content) {
  if (qtBridge.value && typeof qtBridge.value.sendData === 'function') {
    qtBridge.value.sendData(content)
  } else {
    console.log('[Qt Bridge] sendData:', content)
  }
}

// ── 发送处理 ─────────────────────────────────────────

async function handleSend(content) {
  if (isThinking.value) return
  if (!content?.trim()) return

  sendDataToQt(content)
  isThinking.value = true

  try {
    await streamChat({
      query:          content,
      conversationId: '',
      siteId:         '5009992233',
      paperId:        'card_5009992233_001',
      inputModality:  'text',
      onChunk() {},
      onEnd()  { isThinking.value = false },
      onError(err) {
        console.error('[streamChat]', err)
        isThinking.value = false
      },
    })
  } catch {
    isThinking.value = false
  }
}

// ── 模式切换 ─────────────────────────────────────────

function switchToText() {
  mode.value = 'text'
  sendDataToQt(JSON.stringify({
    type: 2,
    data: { status: 'keyboard' },
  }))
}

function switchToVoice() {
  mode.value = 'voice'
  sendDataToQt(JSON.stringify({
    type: 2,
    data: { status: 'voice' },
  }))
}

// ── 语音事件 ─────────────────────────────────────────

function handleVoiceStart() {
  console.log('[语音] 开始录音')
}

async function handleVoiceEnd(duration, blob) {
  isThinking.value = true
  try {
    const { text } = await transcribeAudio(blob)
    if (text) await handleSend(text)
  } catch (err) {
    console.error('[语音转写] 失败:', err)
    isThinking.value = false
  }
}
</script>

<template>
  <div class="overlay">
    <VoiceAssistant
      v-if="mode === 'voice'"
      :is-thinking="isThinking"
      @voice-start="handleVoiceStart"
      @voice-end="handleVoiceEnd"
      @switch-to-text="switchToText"
    />
    <TextInputPanel
      v-else
      :disabled="isThinking"
      @send="handleSend"
      @switch-to-voice="switchToVoice"
    />
  </div>
</template>

<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
  -webkit-tap-highlight-color: transparent;
}

html, body {
  height: 100%;
  font-family: 'PingFang SC', 'Microsoft YaHei', system-ui, -apple-system, sans-serif;
  background: #0F0E14;
}

#app { height: 100%; }
</style>

<style scoped>
.overlay {
  width: 100%;
  height: 100dvh;
  background: transparent;
  display: flex;
  align-items: center;
  justify-content: center;
}
</style>
