<!--
  App.vue — 根组件，负责状态管理和组件编排

  职责：
    - 持有全局共享状态：messages、stats、conversationId
    - 调用 streamChat API，将流式结果写入 messages
    - 将子组件事件（send、voice-start、voice-end）桥接到业务逻辑
    - 不包含任何 UI 细节，UI 全部在子组件内
-->
<script setup>
import { ref, onMounted } from 'vue'
import ChatHeader        from './components/ChatHeader.vue'
import ChatMessages      from './components/ChatMessages.vue'
import ChatInput         from './components/ChatInput.vue'
import ServerConfigPanel from './components/ServerConfigPanel.vue'
import { streamChat, transcribeAudio } from './api/langgraph.js'

const showConfig = ref(false)

// ── 共享状态 ──────────────────────────────────────────

/** 消息列表，所有类型消息均存此处 */
const messages = ref([])

/** 统计信息：token 用量、延迟、查询次数、上下文长度 */
const stats = ref({ tokens: 0, latency: 0, queries: 0, ctx: '0K' })

/** 当前会话 ID，空字符串表示新会话；由 API 返回后自动保存 */
const conversationId = ref('')

// ── 工具函数 ─────────────────────────────────────────

/** 消息列表滚动容器的引用，通过 expose 调用子组件方法 */
const chatMessages = ref(null)

/** 格式化时间为 HH:MM */
function formatTime(date) {
  return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}

// ── Qt Bridge ────────────────────────────────────────

/** Qt ChatBridge 对象，初始化后赋值 */
const qtBridge = ref(null)

/** 初始化 QWebChannel，拿到 bridge 对象 */
onMounted(() => {
  console.log('[Qt Bridge] onMounted, QWebChannel:', typeof QWebChannel, 'qt:', typeof qt)
  if (typeof QWebChannel !== 'undefined' && typeof qt !== 'undefined') {
    new QWebChannel(qt.webChannelTransport, (channel) => {
      qtBridge.value = channel.objects.bridge
      console.log('[Qt Bridge] 初始化成功, bridge:', channel.objects)
    })
  } else {
    console.log('[Qt Bridge] 非 Qt 环境，跳过初始化')
  }
})

/**
 * 将数据发送给 Qt 侧
 * 非 Qt 环境（浏览器开发）时仅打印日志，不报错
 */
function sendDataToQt(content) {
  if (qtBridge.value && typeof qtBridge.value.sendData === 'function') {
    qtBridge.value.sendData(content)
  } else {
    console.log('[Qt Bridge] sendData:', content)
  }
}

// ── 消息处理 ─────────────────────────────────────────

/**
 * 处理用户发送文字消息
 * 1. 追加用户气泡
 * 2. 通过 Qt Bridge 将文本发送给 Qt 侧
 * 3. 创建 AI 占位气泡
 * 4. 调用流式 API，逐字追加到 AI 气泡
 */
async function handleSend(content) {
  const time = formatTime(new Date())

  // 通知 Qt 侧
  sendDataToQt(content)

  // 追加用户消息
  messages.value.push({ id: Date.now(), type: 'user', content, time })
  stats.value.queries++
  chatMessages.value?.scrollToBottom()

  // 创建 AI 回复占位（content 为空时显示 '···'）
  const aiId = Date.now() + 1
  messages.value.push({ id: aiId, type: 'ai', content: '', time: formatTime(new Date()) })
  chatMessages.value?.scrollToBottom()

  const startTime = Date.now()

  await streamChat({
    query:          content,
    conversationId: conversationId.value,
    siteId:         '5009992233',
    paperId:        'card_5009992233_001',
    inputModality:  'text',

    // 每收到一段文字：追加到 AI 气泡，保存 conversationId
    onChunk(answer, cid) {
      if (cid) conversationId.value = cid
      const msg = messages.value.find(m => m.id === aiId)
      if (msg) msg.content += answer
      chatMessages.value?.scrollToBottom()
    },

    // 消息结束：更新 token 统计
    onEnd(usage) {
      stats.value.latency = Date.now() - startTime
      if (usage?.total_tokens) {
        stats.value.tokens += usage.total_tokens
        stats.value.ctx = (stats.value.tokens / 1000).toFixed(1) + 'K'
      }
    },

    // 请求失败：将错误信息写入 AI 气泡
    onError(err) {
      const msg = messages.value.find(m => m.id === aiId)
      if (msg) msg.content = `请求失败: ${err.message}`
    },
  })
}

/**
 * 处理语音录音开始
 * 在消息列表中添加「正在聆听...」系统提示
 */
function handleVoiceStart() {
  messages.value.push({
    id: Date.now(),
    type: 'system',
    icon: '🎤',
    iconColor: '#6c63ff',
    content: '正在聆听...',
    time: formatTime(new Date()),
  })
  chatMessages.value?.scrollToBottom()
}

/**
 * 处理语音录音结束
 * 添加「识别完成」系统提示 + 语音气泡
 * @param {number} duration 录音时长（秒）
 * @param {Blob}   blob     录音音频数据（可用于上传或本地播放）
 */
async function handleVoiceEnd(duration, blob) {
  const time = formatTime(new Date())

  // Blob 转 Object URL，供气泡点击时播放；页面关闭前会自动释放
  const audioUrl = blob ? URL.createObjectURL(blob) : null

  messages.value.push({
    id: Date.now(),
    type: 'voice',
    duration,
    audioUrl,
    time,
  })

  chatMessages.value?.scrollToBottom()

  // 语音转文字 → 发送 AI 对话
  try {
    const { text } = await transcribeAudio(blob)
    if (text) await handleSend(text)
  } catch (err) {
    console.error('[语音转写] 失败:', err)
    messages.value.push({
      id: Date.now(),
      type: 'system',
      icon: '⚠',
      iconColor: '#f44336',
      content: `语音识别失败: ${err.message}`,
      time: formatTime(new Date()),
    })
  }
}
</script>

<template>
  <div class="app-bg">
    <div class="chat-window">

      <!-- 顶部状态栏 -->
      <ChatHeader
        :stats="stats"
        @clear="messages = []"
        @open-config="showConfig = true"
      />

      <!-- 消息列表；ref 用于调用 scrollToBottom -->
      <ChatMessages
        ref="chatMessages"
        :messages="messages"
      />

      <!-- 底部输入区；监听三类事件 -->
      <ChatInput
        @send="handleSend"
        @voice-start="handleVoiceStart"
        @voice-end="handleVoiceEnd"
      />

    </div>

    <!-- 服务端口配置面板 -->
    <ServerConfigPanel :show="showConfig" @close="showConfig = false" />

  </div>
</template>

<style>
/* 全局重置样式 */
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
  -webkit-tap-highlight-color: transparent;
}

html, body {
  height: 100%;
  font-family: 'PingFang SC', 'Microsoft YaHei', system-ui, -apple-system, sans-serif;
  background: #1a1a2e;
}

#app { height: 100%; }
</style>

<style scoped>
/* 页面背景：深色渐变，居中展示聊天窗口 */
.app-bg {
  height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%);
  padding: 16px;
}

/* 聊天窗口主体 */
.chat-window {
  width: 100%;
  max-width: 520px;
  height: 100%;
  max-height: 700px;
  background: #fff;
  border-radius: 16px;
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.4);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* 移动端：全屏无圆角 */
@media (max-width: 480px) {
  .app-bg {
    padding: 0;
    align-items: stretch;
  }

  .chat-window {
    max-height: 100%;
    border-radius: 0;
    max-width: 100%;
  }
}
</style>
