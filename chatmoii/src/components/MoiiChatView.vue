<script setup>
import { ref, reactive, nextTick, onMounted, onUnmounted, triggerRef, watch } from 'vue'
import { useQtBridge } from '@/composables/useQtBridge'
import { useVoiceWs, agentState, wsState, httpFallback } from '@/composables/useVoiceWs'
import { useXunfeiAsr, asrState } from '@/composables/useXunfeiAsr'
import { lightState, hasServerError, ttsPlaying } from '@/composables/useLightState'

const { onAsrEvent, sendDataToQt } = useQtBridge()
const voiceWs = useVoiceWs()
const xunfeiAsr = useXunfeiAsr()

// ── 5 灯状态 → 推送给桌宠端 PetWidget ──────────────────────
watch(lightState, (state) => {
  sendDataToQt({ type: 7, data: { lightState: state } })
})

const messages = ref([])
const input = ref('')
const isRecording = ref(false)
const isStreaming = ref(false)
const recordError = ref('')
const interimText = ref('')      // 讯飞实时识别中间结果
const listRef = ref(null)
const isOffline = ref(!navigator.onLine)
const sessionTime = ref(nowTime())
const voiceMode = ref(1)         // 1=本地模型(Qt KWS), 2=科大讯飞
const useWs = ref(true)          // true=WS 原始逻辑, false=强制 HTTP 降级（调试用）
let pendingAssistantMsg = null   // 当前等待回复的 assistant 消息
let currentAudioEl = null        // 当前正在播放的 Audio 元素
let asrGeneration = 0            // 讯飞 ASR 请求代数，用于跳过过时结果
let autoCloseTimer = null        // 唤醒后自动关闭定时器
let hadTtsResponse = false       // 本次会话是否收到过 TTS 回复
const AUTO_CLOSE_MS = 6000

/** 安排自动关闭（TTS 播完 + 用户不在主动交互中才生效） */
function scheduleAutoClose() {
  cancelAutoClose()
  if (!hadTtsResponse || isStreaming.value) return
  // voiceMode=2 手动录音期间不关闭；voiceMode=1 的 isRecording 仅表示 KWS 被动监听，不阻止关闭
  if (voiceMode.value === 2 && isRecording.value) return
  autoCloseTimer = setTimeout(() => {
    sendDataToQt({ type: 5 })
  }, AUTO_CLOSE_MS)
}

function cancelAutoClose() {
  if (autoCloseTimer) { clearTimeout(autoCloseTimer); autoCloseTimer = null }
}

const quickActions = ['今晚的机位状态', '续杯黑咖 · 冷萃', '昨晚战绩复盘']

function pauseKws() {
  // TTS 播放期间暂停 KWS，防止扬声器回声被麦克风拾取产生循环
  sendDataToQt({ type: 4, data: { pause: true } })
}

function resumeKws() {
  if (!isRecording.value || voiceMode.value === 1) {
    sendDataToQt({ type: 4, data: { pause: false } })
  }
}

function stopAllAudio(doResumeKws = true) {
  if (currentAudioEl) {
    // 先移除事件监听，防止 src='' 触发 onerror 里的 resumeKws
    currentAudioEl.onended = null
    currentAudioEl.onerror = null
    try { currentAudioEl.pause() } catch {}
    currentAudioEl.src = ''       // 释放底层音频资源
    currentAudioEl = null
  }
  if (doResumeKws) {
    ttsPlaying.value = false
    resumeKws()
  }
}

function playAudio(url) {
  stopAllAudio()
  ttsPlaying.value = true
  pauseKws()
  const a = new Audio(url)
  a.onended = () => {
    currentAudioEl = null
    ttsPlaying.value = false
    resumeKws()
  }
  a.onerror = () => {
    currentAudioEl = null
    ttsPlaying.value = false
    resumeKws()
  }
  currentAudioEl = a
  a.play().catch(e => console.warn('[Audio] play failed:', e.message))
}

function scrollToBottom() {
  nextTick(() => {
    if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
  })
}

function nowTime() {
  return new Date().toLocaleTimeString('zh', { hour: '2-digit', minute: '2-digit' })
}

// ── 发送查询（语音 / 键盘统一入口）──────────────────────
function sendQuery(query) {
  if (!query.trim()) return

  // 如果上一轮还在等回复，先结束上一轮的 loading 状态
  if (pendingAssistantMsg && pendingAssistantMsg.loading) {
    pendingAssistantMsg.loading = false
    if (!pendingAssistantMsg.content) pendingAssistantMsg.content = '（已跳过）'
  }

  // 如果 agent 正在 speaking → 先打断 + 停播（不 resumeKws，马上发新请求）
  if (agentState.value === 'speaking' || currentAudioEl) {
    stopAllAudio(false)
    ttsPlaying.value = false
    if (agentState.value === 'speaking') voiceWs.interrupt()
  }

  isStreaming.value = true
  recordError.value = ''

  // 用户气泡
  messages.value.push({
    id: Date.now(), role: 'user', time: nowTime(), content: query,
  })
  scrollToBottom()

  // 占位 assistant 气泡
  pendingAssistantMsg = {
    id: Date.now() + 1, role: 'assistant', time: nowTime(),
    content: '', loading: true,
  }
  messages.value.push(pendingAssistantMsg)
  scrollToBottom()

  // 通过 WS 或 HTTP 降级发送文本
  if (!useWs.value) {
    // 强制 HTTP 模式（调试用）
    console.log('[MoiiChat] 强制 HTTP 模式发送:', query)
    voiceWs.sendUserTextHttp(query)
  } else if (wsState.value === 'connected') {
    voiceWs.sendUserText(query)
  } else if (httpFallback.value) {
    // WS 连不上，走 HTTP 降级（纯文字，无 TTS）
    console.log('[MoiiChat] WS 不可用，HTTP 降级发送:', query)
    voiceWs.sendUserTextHttp(query)
  } else {
    pendingAssistantMsg.loading = false
    pendingAssistantMsg.content = '后端未连接，请检查网络'
    pendingAssistantMsg.error = true
    isStreaming.value = false
    triggerRef(messages)
    return
  }

  // 超时保护：60s 内没收到任何回复才提示超时
  const timeoutMsg = pendingAssistantMsg
  setTimeout(() => {
    if (isStreaming.value && timeoutMsg?.loading && !timeoutMsg.content) {
      timeoutMsg.loading = false
      timeoutMsg.content = '（请求超时）'
      isStreaming.value = false
      triggerRef(messages)
    }
  }, 60000)
}

function showError(msg, duration = 3000) {
  recordError.value = msg
  setTimeout(() => { recordError.value = '' }, duration)
}

// 网络状态
function onOnline()  { isOffline.value = false }
function onOffline() { isOffline.value = true }

// ── 生命周期 ──────────────────────────────────────────────
let _unsubAsr = null
let _unsubs = []     // voiceWs 事件取消函数

// ── 页面隐藏/关闭时清理录音状态 ─────────────────────────
function cleanupRecording() {
  if (isRecording.value) {
    if (voiceMode.value === 2) {
      xunfeiAsr.cleanup()
    } else {
      sendDataToQt({ type: 4, data: { pause: true } })
    }
    isRecording.value = false
    interimText.value = ''
  }
  stopAllAudio(false)  // 窗口关闭时不发 resume，由 Qt 端 dialogClosed 统一处理
  if (isStreaming.value) {
    isStreaming.value = false
    if (pendingAssistantMsg?.loading) {
      pendingAssistantMsg.loading = false
      if (!pendingAssistantMsg.content) pendingAssistantMsg.content = ''
      triggerRef(messages)
    }
  }
}

function onVisibilityChange() {
  if (document.hidden) cleanupRecording()
}

function onBeforeUnload() {
  cleanupRecording()
}

onMounted(async () => {
  window.addEventListener('online', onOnline)
  window.addEventListener('offline', onOffline)
  document.addEventListener('visibilitychange', onVisibilityChange)
  window.addEventListener('beforeunload', onBeforeUnload)

  // 读取 voiceMode 配置（1=本地模型, 2=科大讯飞）
  try {
    const res = await fetch('/api/config')
    const cfg = await res.json()
    voiceMode.value = cfg.voiceMode || 1
  } catch {
    // Chrome 开发模式下从 .env 读取
    voiceMode.value = Number(import.meta.env.VITE_VOICE_MODE) || 1
  }

  // 连接后端 WS（用于发送文本和接收回复）
  voiceWs.connect()

  // ── WS 下行事件 ────────────────────────────────────────

  // agent_text → 填充 assistant 气泡
  _unsubs.push(voiceWs.on('agentText', (text) => {
    if (!text) {
      if (pendingAssistantMsg) {
        pendingAssistantMsg.loading = false
        pendingAssistantMsg.content = ''
      }
      isStreaming.value = false
      triggerRef(messages)
      return
    }
    if (pendingAssistantMsg) {
      pendingAssistantMsg.content = text
      pendingAssistantMsg.loading = false
    }
    triggerRef(messages)
    scrollToBottom()
  }))

  // agent_audio → mp3 就绪，挂到 assistant 气泡 + 自动播放
  _unsubs.push(voiceWs.on('agentAudio', (blobUrl) => {
    hadTtsResponse = true
    cancelAutoClose()  // TTS 播放中不关闭
    // 释放旧消息的 Blob URL，防止内存泄漏
    if (pendingAssistantMsg?.audioUrl) {
      URL.revokeObjectURL(pendingAssistantMsg.audioUrl)
    }
    if (pendingAssistantMsg) {
      pendingAssistantMsg.audioUrl = blobUrl
    }
    // 自动播放最新的音频（不在段间 resumeKws，避免触发 6s 对话超时）
    stopAllAudio(false)
    ttsPlaying.value = true
    pauseKws()  // 暂停 KWS 防回声，TTS 播完后 resumeKws 自动恢复
    const a = new Audio(blobUrl)
    a.onended = () => {
      currentAudioEl = null
      ttsPlaying.value = false
      URL.revokeObjectURL(blobUrl)
      resumeKws()
      scheduleAutoClose()  // TTS 播完，开始倒计时
    }
    a.onerror = () => {
      currentAudioEl = null
      ttsPlaying.value = false
      URL.revokeObjectURL(blobUrl)
      resumeKws()
      scheduleAutoClose()  // TTS 出错也开始倒计时
    }
    currentAudioEl = a
    a.play().catch(e => console.warn('[Audio] autoplay blocked:', e.message))
    scrollToBottom()
  }))

  // agent_done → 标记流结束
  _unsubs.push(voiceWs.on('agentDone', () => {
    isStreaming.value = false
    triggerRef(messages)
    scrollToBottom()
    // 纯文字回复（无 TTS 音频）时，也要安排自动关闭
    if (!currentAudioEl) {
      hadTtsResponse = true
      scheduleAutoClose()
    }
  }))

  // error → 显示在气泡 + 标记 5 灯错误态
  _unsubs.push(voiceWs.on('error', (reason) => {
    if (reason === 'ws_fallback_http') {
      // WS 重连多次失败，已降级到 HTTP 模式
      showError('语音连接失败，已切换到文字模式', 5000)
      return
    }
    hasServerError.value = true
    if (reason === 'chat_failed') {
      if (pendingAssistantMsg) {
        pendingAssistantMsg.loading = false
        pendingAssistantMsg.error = true
        pendingAssistantMsg.content = '我没听清，再说一遍呗'
      }
    } else if (reason === 'tts_failed') {
      if (pendingAssistantMsg) pendingAssistantMsg.loading = false
    } else {
      showError(`语音服务错误: ${reason}`)
      if (pendingAssistantMsg) pendingAssistantMsg.loading = false
    }
    isStreaming.value = false
    triggerRef(messages)
    scrollToBottom()
  }))

  // ── Qt ASR 事件 ────────────────────────────────────────
  _unsubAsr = onAsrEvent(({ event, text }) => {
    if (event === 'windowClose') {
      // Qt 关闭聊天窗口（ESC / 点关闭）→ 清理录音和播放
      asrState.value = 'idle'  // 重置蓝灯状态
      ttsPlaying.value = false // 重置绿灯状态
      cancelAutoClose()
      cleanupRecording()
    } else if (event === 'wakeUp') {
      sessionTime.value = nowTime()
      hadTtsResponse = false  // 新会话，等 TTS 回复后才启用自动关闭
      cancelAutoClose()
      if (text.trim() && text.trim() !== 'click') {
        // 唤醒词触发
        sendQuery(text.trim())
        // voiceMode=1：唤醒后自动进入录音状态（KWS 已在对话模式）
        if (voiceMode.value === 1) {
          isRecording.value = true
        }
      }
    } else if (event === 'speechStarted') {
      // 本地模型检测到用户开始说话 → 触发蓝灯
      if (voiceMode.value === 1) {
        asrState.value = 'recording'
      }
    } else if (event === 'asrText') {
      // 本地模型推送的识别文本（voiceMode=1，KWS 对话模式下自动接收）
      // 一句话说完 → 恢复 idle（蓝灯灭）
      if (voiceMode.value === 1) {
        asrState.value = 'idle'
      }
      if (voiceMode.value === 1 && text.trim()) {
        cancelAutoClose()  // 用户说话了，取消自动关闭
        // TTS 正在播放时，用户语音打断 → 停 TTS 但不 resumeKws（马上要发新请求）
        if (currentAudioEl) {
          stopAllAudio(false)
          ttsPlaying.value = false
        }
        sendQuery(text.trim())
      }
    }
  })
})

onUnmounted(() => {
  window.removeEventListener('online', onOnline)
  window.removeEventListener('offline', onOffline)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  window.removeEventListener('beforeunload', onBeforeUnload)
  _unsubAsr?.()
  _unsubs.forEach(fn => fn())
  cleanupRecording()
  messages.value.forEach(m => {
    if (m.audioUrl) URL.revokeObjectURL(m.audioUrl)
  })
  messages.value = []
  pendingAssistantMsg = null
  voiceWs.close()
})

// ── 键盘输入 ──────────────────────────────────────────────
function send(text) {
  const t = (text || input.value).trim()
  if (!t || isOffline.value) return
  cancelAutoClose()
  input.value = ''
  sendQuery(t)
}

function onKeydown(e) {
  if (e.key === 'Enter') { e.preventDefault(); send() }
}

// ── 麦克风按钮：手动开启/关闭语音监听 ────────────────────
function toggleMic() {
  if (isOffline.value) return
  cancelAutoClose()  // 用户操作，取消自动关闭

  // TTS 正在播放时，点击麦克风 → 打断 TTS + 恢复 KWS 监听
  if (currentAudioEl) {
    stopAllAudio()
    if (voiceMode.value === 1) {
      // voiceMode=1：stopAllAudio 已 resumeKws，KWS 仍在对话模式，直接开始监听
      isRecording.value = true
      return
    }
  }

  if (isRecording.value) {
    // ── 停止录音 ──
    isRecording.value = false
    if (voiceMode.value === 2) {
      xunfeiAsr.stop()
    } else {
      // voiceMode=1：通知 Qt 停止本地 ASR 监听
      sendDataToQt({ type: 4, data: { pause: true } })
    }
  } else {
    // ── 开始录音 ──
    isRecording.value = true
    interimText.value = ''
    recordError.value = ''

    if (voiceMode.value === 2) {
      // 暂停 KWS + 取消对话超时（用户正在交互，不应自动关闭）
      sendDataToQt({ type: 4, data: { pause: true } })
      // 科大讯飞实时语音识别（每次开启递增代数，旧回调自动失效）
      const gen = ++asrGeneration
      xunfeiAsr.start({
        onStart: () => {
          console.log('[MoiiChat] 讯飞 ASR 开始录音')
        },
        onInterim: (text) => {
          if (gen !== asrGeneration) return
          interimText.value = text
        },
        onResult: (text) => {
          if (gen !== asrGeneration) return
          interimText.value = ''
          if (text.trim()) sendQuery(text.trim())
        },
        onError: (msg) => {
          if (gen !== asrGeneration) return
          interimText.value = ''
          // 讯飞连接失败 → 自动回退到本地模型
          if (msg.includes('讯飞连接失败') || msg.includes('讯飞配置缺失') || msg.includes('requestAsrUrl 超时') || msg.includes('录音失败') || msg.includes('麦克风权限被拒绝')) {
            console.warn('[MoiiChat] 讯飞连接失败，回退到本地模型 voiceMode=1')
            voiceMode.value = 1
            isRecording.value = true  // 切到本地模式后自动进入录音状态（KWS 对话模式监听中）
            // 通知 Qt 切换 voiceMode=1，Qt 端会自动 startListening + startDialogue
            sendDataToQt({ type: 6, data: { voiceMode: 1 } })
            showError('讯飞连接失败，已切换到本地语音模式')
            return
          }
          // 其他错误（麦克风权限拒绝 / ASR 服务器错误等）：恢复状态 + KWS
          isRecording.value = false
          sendDataToQt({ type: 4, data: { pause: false } })
          showError(msg)
        },
        onEnd: () => {
          if (gen !== asrGeneration) return
          interimText.value = ''
          isRecording.value = false  // 静音自动停止或正常结束都同步状态
          // 恢复 KWS + 对话超时（若有 TTS 播放会再次暂停，无影响）
          sendDataToQt({ type: 4, data: { pause: false } })
        },
      })
    } else {
      // voiceMode=1：通知 Qt 开始本地模型 ASR 监听
      sendDataToQt({ type: 4, data: { pause: false } })
    }
  }
}
</script>

<template>
  <div class="chat-view">
    <!-- Top bar -->
    <div class="top-bar">
      <div class="session-info">
        <span class="session-dot" :class="'dot-' + lightState" />
        <span class="session-text">本次会话 · {{ sessionTime }} 起</span>
      </div>
      <button class="history-btn">⌛ 历史</button>
    </div>

    <!-- 离线 banner -->
    <div v-if="isOffline" class="offline-banner">已离线</div>

    <!-- Messages -->
    <div class="msg-area" ref="listRef">
      <div v-for="m in messages" :key="m.id" class="msg-row" :class="m.role">
        <div v-if="m.role === 'assistant'" class="avatar">M</div>
        <div class="msg-col" :class="m.role">
          <div class="bubble" :class="[m.role, { error: m.error }]">
            <span v-if="m.content">{{ m.content }}</span>
            <span v-if="m.loading" class="cursor-blink">▋</span>
          </div>
          <!-- 音频已自动播放，暂不显示手动播放按钮 -->
          <div class="msg-time">{{ m.time }}</div>
        </div>
      </div>
    </div>

    <!-- Quick actions（暂时屏蔽） -->

    <!-- Input -->
    <div class="input-bar">
      <button
        class="icon-btn"
        :class="'light-' + lightState"
        :disabled="isOffline"
        @click="toggleMic"
        :title="isRecording ? '点击停止录音' : '点击开始语音输入'"
      >
        <!-- 录音中（blue）：方块停止图标 -->
        <svg v-if="lightState === 'blue'" width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
          <rect x="6" y="6" width="12" height="12" rx="2"/>
        </svg>
        <!-- thinking（yellow）：旋转加载圈 -->
        <svg v-else-if="lightState === 'yellow'" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" class="spin">
          <circle cx="12" cy="12" r="10" stroke-opacity="0.25"/>
          <path d="M12 2a10 10 0 0 1 10 10" stroke-linecap="round"/>
        </svg>
        <!-- 默认：麦克风图标（grey / green / red） -->
        <svg v-else width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <rect x="9" y="3" width="6" height="12" rx="3" />
          <path d="M5 11a7 7 0 0014 0M12 18v3" />
        </svg>
      </button>
<!--      <button class="icon-btn" title="拍照">-->
<!--        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">-->
<!--          <path d="M4 8h3l2-2h6l2 2h3v12H4V8z" />-->
<!--          <circle cx="12" cy="14" r="4" />-->
<!--        </svg>-->
<!--      </button>-->
      <input
        v-model="input"
        class="text-input"
        :placeholder="isStreaming ? '回复中…' : isRecording ? (interimText || '聆听中，点击麦克风停止…') : '告诉小墨您需要什么'"
        :disabled="isOffline"
        @keydown="onKeydown"
      />
      <span v-if="recordError" class="record-error">{{ recordError }}</span>
      <button class="send-btn" :class="{ ready: input.trim() }" @click="send()" :disabled="isOffline">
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
  background: var(--moii-text2);
  box-shadow: none;
  transition: background 0.2s, box-shadow 0.2s;
}

.session-dot.dot-grey  { background: var(--moii-text2); box-shadow: none; }
.session-dot.dot-blue  { background: #3b82f6; box-shadow: 0 0 6px #3b82f6; }
.session-dot.dot-yellow { background: #eab308; box-shadow: 0 0 6px #eab308; }
.session-dot.dot-green { background: #22c55e; box-shadow: 0 0 6px #22c55e; }
.session-dot.dot-red   { background: var(--moii-danger); box-shadow: 0 0 6px var(--moii-danger); }

.session-text {
  font-family: var(--moii-font-mono);
  font-size: 15px;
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
  font-size: 15px;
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
  font-size: 15px;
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
  font-size: 15px;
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

.audio-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: color-mix(in oklch, var(--moii-accent) 12%, transparent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 25%, transparent);
  border-radius: 6px;
  color: var(--moii-accent);
  padding: 3px 8px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  cursor: pointer;
  margin-top: 2px;
}

.audio-btn:hover {
  background: color-mix(in oklch, var(--moii-accent) 20%, transparent);
  border-color: color-mix(in oklch, var(--moii-accent) 40%, transparent);
}

.audio-btn:active {
  transform: scale(0.95);
}

.msg-time {
  font-family: var(--moii-font-mono);
  font-size: 15px;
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
  font-size: 15px;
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

/* ── 5 灯 UI 颜色态 ── */

/* 灰 = idle */
.icon-btn.light-grey {
  background: var(--moii-bg2);
  border-color: var(--moii-line);
  color: var(--moii-text2);
}

/* 蓝 = listening（用户说话中） */
.icon-btn.light-blue {
  background: color-mix(in oklch, #3b82f6 16%, transparent);
  border-color: color-mix(in oklch, #3b82f6 50%, transparent);
  color: #3b82f6;
  animation: pulse-ring-blue 1.2s ease-out infinite;
}

/* 黄 = thinking */
.icon-btn.light-yellow {
  background: color-mix(in oklch, #eab308 16%, transparent);
  border-color: color-mix(in oklch, #eab308 40%, transparent);
  color: #eab308;
}

/* 绿 = speaking */
.icon-btn.light-green {
  background: color-mix(in oklch, #22c55e 16%, transparent);
  border-color: color-mix(in oklch, #22c55e 40%, transparent);
  color: #22c55e;
  animation: pulse-ring-green 1.2s ease-out infinite;
}

/* 红 = error */
.icon-btn.light-red {
  background: color-mix(in oklch, var(--moii-danger) 16%, transparent);
  border-color: color-mix(in oklch, var(--moii-danger) 50%, transparent);
  color: var(--moii-danger);
}

@keyframes pulse-ring-blue {
  0%   { box-shadow: 0 0 0 0   color-mix(in oklch, #3b82f6 35%, transparent); }
  70%  { box-shadow: 0 0 0 6px transparent; }
  100% { box-shadow: 0 0 0 0   transparent; }
}

@keyframes pulse-ring-green {
  0%   { box-shadow: 0 0 0 0   color-mix(in oklch, #22c55e 35%, transparent); }
  70%  { box-shadow: 0 0 0 6px transparent; }
  100% { box-shadow: 0 0 0 0   transparent; }
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.spin {
  animation: spin 0.8s linear infinite;
}

/* 离线 banner */
.offline-banner {
  padding: 4px 0;
  text-align: center;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  letter-spacing: 0.08em;
  color: var(--moii-danger);
  background: color-mix(in oklch, var(--moii-danger) 10%, var(--moii-bg1));
  border-bottom: 1px solid color-mix(in oklch, var(--moii-danger) 30%, transparent);
  flex-shrink: 0;
}

/* 麦克风抖动 */
@keyframes shake {
  0%, 100% { transform: translateX(0); }
  20%  { transform: translateX(-3px); }
  40%  { transform: translateX(3px); }
  60%  { transform: translateX(-2px); }
  80%  { transform: translateX(2px); }
}

.icon-btn.shake {
  animation: shake 0.5s ease;
}

.record-error {
  display: flex;
  align-items: center;
  gap: 6px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-danger);
  white-space: nowrap;
  flex-shrink: 0;
  letter-spacing: 0.04em;
}

.retry-btn {
  background: transparent;
  border: 1px solid color-mix(in oklch, var(--moii-danger) 50%, transparent);
  color: var(--moii-danger);
  font-family: var(--moii-font-mono);
  font-size: 15px;
  padding: 1px 6px;
  border-radius: 4px;
  cursor: pointer;
  letter-spacing: 0.04em;
}

.retry-btn:hover {
  background: color-mix(in oklch, var(--moii-danger) 12%, transparent);
}

.text-input {
  flex: 1;
  height: 34px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
  color: var(--moii-text0);
  font-family: var(--moii-font-ui);
  font-size: 15px;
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
