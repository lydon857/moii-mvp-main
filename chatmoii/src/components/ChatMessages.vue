<!--
  ChatMessages.vue — 消息列表

  Props:
    messages  Array — 消息数组，每条格式：
      { id, type: 'user'|'ai'|'system'|'voice', content, time, icon?, iconColor?, duration? }

  Expose:
    scrollToBottom()  — 父组件可调用，强制滚动到底部
-->
<script setup>
import { ref, nextTick } from 'vue'

defineProps({
  messages: {
    type: Array,
    required: true,
  },
})

// 当前正在播放的消息 id，用于切换波形动画状态
const playingId = ref(null)
// 当前 Audio 实例，点击同一条时暂停
let currentAudio = null

/**
 * 点击语音气泡：播放 / 暂停
 * @param {object} msg 消息对象，包含 audioUrl
 */
function togglePlay(msg) {
  if (!msg.audioUrl) return

  // 点击同一条：暂停
  if (playingId.value === msg.id) {
    currentAudio?.pause()
    currentAudio = null
    playingId.value = null
    return
  }

  // 切换到新的一条：先停当前
  if (currentAudio) {
    currentAudio.pause()
    currentAudio = null
  }

  const audio = new Audio(msg.audioUrl)
  currentAudio  = audio
  playingId.value = msg.id

  audio.play()
  // 播放结束后恢复图标
  audio.onended = () => {
    playingId.value = null
    currentAudio = null
  }
}

// 滚动容器 DOM 引用
const container = ref(null)

/**
 * 滚动到消息列表底部
 * 使用 nextTick 确保 DOM 更新后再滚动
 */
async function scrollToBottom() {
  await nextTick()
  if (container.value) {
    container.value.scrollTop = container.value.scrollHeight
  }
}

// 暴露给父组件调用
defineExpose({ scrollToBottom })
</script>

<template>
  <main class="chat-messages" ref="container">
    <div
      v-for="msg in messages"
      :key="msg.id"
      class="message-row"
      :class="msg.type"
    >
      <!-- AI 流式回复：左侧带机器人图标，支持多行换行 -->
      <template v-if="msg.type === 'ai'">
        <div class="msg-left">
          <span class="msg-bullet" style="color:#6c63ff">●</span>
          <span class="msg-icon">🤖</span>
          <!-- content 为空时显示等待占位符 -->
          <span class="msg-content ai-content">{{ msg.content || '···' }}</span>
        </div>
        <span class="msg-time">{{ msg.time }}</span>
      </template>

      <!-- 系统消息：网络状态、录音状态等提示 -->
      <template v-else-if="msg.type === 'system'">
        <div class="msg-left">
          <span class="msg-bullet" :style="{ color: msg.iconColor }">●</span>
          <span class="msg-icon">{{ msg.icon }}</span>
          <span class="msg-content">{{ msg.content }}</span>
        </div>
        <span class="msg-time">{{ msg.time }}</span>
      </template>

      <!-- 用户文字消息：右侧紫色气泡 -->
      <template v-else-if="msg.type === 'user'">
        <div class="user-msg-row">
          <span class="user-bubble">{{ msg.content }}</span>
          <span class="msg-time user-time">{{ msg.time }}</span>
        </div>
      </template>

      <!-- 用户语音消息：右侧带波形动画的气泡，点击可播放 -->
      <template v-else-if="msg.type === 'voice'">
        <div class="user-msg-row">
          <div
            class="voice-bubble"
            :class="{ playing: playingId === msg.id }"
            @click="togglePlay(msg)"
          >
            <!-- 播放中显示暂停图标，否则显示播放图标 -->
            <svg v-if="playingId === msg.id" class="voice-mic-icon" width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
              <path d="M6 19h4V5H6v14zm8-14v14h4V5h-4z"/>
            </svg>
            <svg v-else class="voice-mic-icon" width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
              <path d="M8 5v14l11-7z"/>
            </svg>

            <!-- 播放中：波形动画持续跳动；未播放：静止 -->
            <div class="waveform">
              <span
                v-for="i in 12" :key="i"
                class="wave-bar"
                :class="{ active: playingId === msg.id }"
                :style="{ animationDelay: (i * 0.08) + 's' }"
              ></span>
            </div>
            <span class="voice-duration">{{ msg.duration }}"</span>
          </div>
          <span class="msg-time user-time">{{ msg.time }}</span>
        </div>
      </template>
    </div>

    <!-- 底部提示：连续在线时长，有消息时才显示 -->
    <div class="tip-bar" v-if="messages.length > 0">
      <span class="tip-icon">💡</span>
      <span class="tip-text">保持专注，有问题随时问我</span>
    </div>
  </main>
</template>

<style scoped>
.chat-messages {
  flex: 1;
  overflow-y: auto;
  padding: 10px 0 4px;
  scroll-behavior: smooth;
}

/* 自定义滚动条 */
.chat-messages::-webkit-scrollbar { width: 4px; }
.chat-messages::-webkit-scrollbar-thumb {
  background: #e0e0e0;
  border-radius: 2px;
}

/* 每条消息行的基础布局 */
.message-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 14px;
  gap: 8px;
  animation: fadeIn 0.2s ease;
}

/* AI 消息行顶部对齐，避免多行时图标居中错位 */
.message-row.ai {
  align-items: flex-start;
}

@keyframes fadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to   { opacity: 1; transform: translateY(0); }
}

/* ── 左侧消息（system / ai）布局 ── */
.message-row.system .msg-left,
.message-row.ai .msg-left {
  display: flex;
  align-items: center;
  gap: 5px;
  flex: 1;
  min-width: 0;
}

.message-row.ai .msg-left {
  align-items: flex-start; /* AI 多行时顶部对齐 */
}

.msg-bullet {
  font-size: 8px;
  flex-shrink: 0;
}

.msg-icon {
  font-size: 13px;
  flex-shrink: 0;
  line-height: 1;
}

/* 系统消息：单行截断 */
.msg-content {
  font-size: 13px;
  color: #333;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* AI 消息：允许换行，保留原始换行符 */
.ai-content {
  white-space: pre-wrap;
  overflow: visible;
  text-overflow: unset;
  word-break: break-all;
  line-height: 1.6;
}

.msg-time {
  font-size: 11px;
  color: #bbb;
  flex-shrink: 0;
  white-space: nowrap;
}

/* ── 用户消息（右侧） ── */
.message-row.user,
.message-row.voice {
  justify-content: flex-end;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
  padding-top: 4px;
  padding-bottom: 4px;
}

.user-msg-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.user-bubble {
  display: inline-block;
  background: #6c63ff;
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  padding: 7px 18px;
  border-radius: 20px;
  cursor: default;
  letter-spacing: 0.5px;
}

.user-time {
  color: #bbb;
  font-size: 11px;
}

/* ── 语音气泡 ── */
.voice-bubble {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: #6c63ff;
  color: #fff;
  padding: 9px 14px;
  border-radius: 22px;
  min-width: 160px;
  max-width: 240px;
}

.voice-mic-icon {
  flex-shrink: 0;
  opacity: 0.9;
}

.waveform {
  display: flex;
  align-items: center;
  gap: 2.5px;
  flex: 1;
  height: 20px;
}

.wave-bar {
  display: block;
  width: 3px;
  border-radius: 2px;
  background: rgba(255, 255, 255, 0.85);
  /* 默认静止，播放中才启动动画 */
  animation: none;
  opacity: 0.5;
}

.wave-bar.active {
  animation: wave 1.2s ease-in-out infinite alternate;
  opacity: 1;
}

/* 波形柱子高度参差不齐，形成波浪感 */
.wave-bar:nth-child(1)  { height: 6px; }
.wave-bar:nth-child(2)  { height: 12px; }
.wave-bar:nth-child(3)  { height: 18px; }
.wave-bar:nth-child(4)  { height: 10px; }
.wave-bar:nth-child(5)  { height: 16px; }
.wave-bar:nth-child(6)  { height: 8px; }
.wave-bar:nth-child(7)  { height: 20px; }
.wave-bar:nth-child(8)  { height: 12px; }
.wave-bar:nth-child(9)  { height: 16px; }
.wave-bar:nth-child(10) { height: 8px; }
.wave-bar:nth-child(11) { height: 14px; }
.wave-bar:nth-child(12) { height: 6px; }

@keyframes wave {
  from { opacity: 0.5; transform: scaleY(0.6); }
  to   { opacity: 1;   transform: scaleY(1); }
}

.voice-duration {
  font-size: 13px;
  font-weight: 600;
  opacity: 0.9;
  flex-shrink: 0;
}

/* ── 底部提示栏 ── */
.tip-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px 4px;
  margin-top: 4px;
}

.tip-icon { font-size: 14px; }

.tip-text {
  font-size: 12px;
  color: #e6a817;
  font-weight: 500;
}
</style>
