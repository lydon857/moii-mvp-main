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
import { ref, computed } from 'vue'
import lamejs from 'lamejs'

/**
 * 将 WebM/Opus Blob 转换为 MP3 Blob
 * 流程：WebM → AudioBuffer (PCM) → lamejs → MP3
 */
async function convertToMp3(webmBlob) {
  const arrayBuffer = await webmBlob.arrayBuffer()
  const audioCtx = new AudioContext()
  const audioBuffer = await audioCtx.decodeAudioData(arrayBuffer)
  audioCtx.close()

  const numChannels = Math.min(audioBuffer.numberOfChannels, 2)
  const sampleRate = audioBuffer.sampleRate
  const bitRate = 128

  const mp3Encoder = new lamejs.Mp3Encoder(numChannels, sampleRate, bitRate)
  const mp3Data = []

  // 获取 PCM 数据并转换为 Int16
  const toInt16 = (floatArr) => {
    const int16 = new Int16Array(floatArr.length)
    for (let i = 0; i < floatArr.length; i++) {
      const s = Math.max(-1, Math.min(1, floatArr[i]))
      int16[i] = s < 0 ? s * 0x8000 : s * 0x7fff
    }
    return int16
  }

  const left = toInt16(audioBuffer.getChannelData(0))
  const right = numChannels > 1 ? toInt16(audioBuffer.getChannelData(1)) : left

  const blockSize = 1152
  for (let i = 0; i < left.length; i += blockSize) {
    const leftChunk = left.subarray(i, i + blockSize)
    const rightChunk = right.subarray(i, i + blockSize)
    const encoded = numChannels > 1
      ? mp3Encoder.encodeBuffer(leftChunk, rightChunk)
      : mp3Encoder.encodeBuffer(leftChunk)
    if (encoded.length > 0) mp3Data.push(encoded)
  }

  const flushed = mp3Encoder.flush()
  if (flushed.length > 0) mp3Data.push(flushed)

  return new Blob(mp3Data, { type: 'audio/mp3' })
}

const emit = defineEmits(['send', 'voice-start', 'voice-end'])

// ── 文字输入状态 ──────────────────────────────────────
const inputText   = ref('')
const inputRef    = ref(null)
const isComposing = ref(false) // 是否正在输入法选字中

// ── 语音状态 ─────────────────────────────────────────
const isVoiceMode   = ref(false) // 当前是否处于语音输入模式
const isRecording   = ref(false) // 当前是否正在录音
const recordTimer   = ref(null)  // 计时器句柄
const recordSeconds = ref(0)     // 已录音秒数
const recordError   = ref('')    // 录音错误信息（麦克风被拒等）

// MediaRecorder 相关
let mediaRecorder = null  // MediaRecorder 实例
let audioChunks   = []    // 录音数据块，停止后合并为完整音频

// 发送按钮是否可点击（有文字内容才激活）
const canSend = computed(() => inputText.value.trim().length > 0)

// ── 文字发送 ─────────────────────────────────────────

/** 发送当前输入框内容 */
function send() {
  const content = inputText.value.trim()
  if (!content) return
  emit('send', content)
  inputText.value = ''
}

/** Enter 键发送，输入法选字中不触发 */
function handleKeydown(e) {
  if (e.key === 'Enter' && !isComposing.value) {
    e.preventDefault()
    send()
  }
}

/** 快捷操作按钮：直接以预设文字发送 */
function quickAction(text) {
  emit('send', text)
}

// ── 语音模式切换 ──────────────────────────────────────

/** 切换到语音输入模式 */
function switchToVoice() {
  isVoiceMode.value = true
}

/** 切换回文字输入模式，若正在录音则先停止 */
function switchToText() {
  isVoiceMode.value = false
  if (isRecording.value) stopRecording()
}

// ── 录音控制 ─────────────────────────────────────────

/** 切换录音开关 */
function toggleRecord() {
  isRecording.value ? stopRecording() : startRecording()
}

/**
 * 开始录音
 * 1. 申请麦克风权限（Qt 侧需提前授权 MediaAudioCapture）
 * 2. 创建 MediaRecorder，监听数据块
 * 3. 启动计时器，最长 60 秒自动停止
 */
async function startRecording() {
  recordError.value = ''
  audioChunks = []

  try {
    // 申请麦克风权限，Qt 侧必须在 featurePermissionRequested 中授权
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })

    // 创建录音器，优先使用 webm/opus，不支持则降级
    const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
      ? 'audio/webm;codecs=opus'
      : 'audio/webm'

    mediaRecorder = new MediaRecorder(stream, { mimeType })

    // 每次有数据块时收集
    mediaRecorder.ondataavailable = (e) => {
      if (e.data.size > 0) audioChunks.push(e.data)
    }

    // 录音停止后：合并数据，转码为 MP3，通知父组件
    mediaRecorder.onstop = async () => {
      // 停止所有音轨，释放麦克风占用
      stream.getTracks().forEach(t => t.stop())

      const webmBlob = new Blob(audioChunks, { type: mimeType })
      let finalBlob = webmBlob
      try {
        finalBlob = await convertToMp3(webmBlob)
      } catch (e) {
        console.warn('MP3 转码失败，回退使用 WebM:', e)
      }
      // 通知父组件：携带时长（秒）和音频 Blob（MP3 格式）
      emit('voice-end', recordSeconds.value || 1, finalBlob)
    }

    mediaRecorder.start()
    isRecording.value   = true
    recordSeconds.value = 0
    emit('voice-start')

    // 计时器：每秒 +1，超过 60 秒自动停止
    recordTimer.value = setInterval(() => {
      recordSeconds.value++
      if (recordSeconds.value >= 60) stopRecording()
    }, 1000)

  } catch (err) {
    // 常见原因：用户拒绝麦克风权限，或 Qt 未授权
    recordError.value = err.name === 'NotAllowedError'
      ? '麦克风权限被拒绝'
      : `录音失败: ${err.message}`
  }
}

/**
 * 停止录音
 * 清理计时器 → 调用 mediaRecorder.stop()
 * 实际的 emit('voice-end') 在 onstop 回调中触发
 */
function stopRecording() {
  if (!isRecording.value) return
  isRecording.value = false
  clearInterval(recordTimer.value)
  mediaRecorder?.stop()
}
</script>

<template>
  <footer class="chat-footer">

    <!-- ── 文字输入模式 ── -->
    <div v-if="!isVoiceMode" class="input-row">
      <!-- 麦克风按钮：切换到语音模式 -->
      <button class="mic-btn" @click="switchToVoice">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
          <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm-1-9c0-.55.45-1 1-1s1 .45 1 1v6c0 .55-.45 1-1 1s-1-.45-1-1V5zm6 6c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
        </svg>
      </button>

      <input
        ref="inputRef"
        v-model="inputText"
        type="text"
        placeholder="输入消息..."
        @keydown="handleKeydown"
        @compositionstart="isComposing = true"
        @compositionend="isComposing = false"
      />

      <!-- 发送按钮：有内容时变紫色激活 -->
      <button class="send-btn" :class="{ active: canSend }" @click="send">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
          <path d="M4 12l1.41 1.41L11 7.83V20h2V7.83l5.58 5.59L20 12l-8-8-8 8z"/>
        </svg>
      </button>
    </div>

    <!-- ── 语音输入模式 ── -->
    <div v-else class="voice-input-row">
      <div class="voice-center">
        <!-- 大麦克风按钮：录音中变红并脉冲 -->
        <button
          class="big-mic-btn"
          :class="{ recording: isRecording }"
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

      <!-- 切回键盘按钮（右侧绝对定位） -->
      <button class="keyboard-btn" @click="switchToText">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
          <path d="M20 5H4c-1.1 0-2 .9-2 2v10c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm-9 3h2v2h-2V8zm0 3h2v2h-2v-2zM8 8h2v2H8V8zm0 3h2v2H8v-2zm-1 5H5v-2h2v2zm10 0H7v-2h10v2zm0-3h-2v-2h2v2zm0-3h-2V8h2v2zm-3 3h-2v-2h2v2zm0-3h-2V8h2v2z"/>
        </svg>
      </button>
    </div>

    <!-- ── 快捷操作栏 ── -->
    <div class="quick-actions">
      <button class="quick-btn" @click="quickAction('锁屏')">
        <span class="quick-icon">🔒</span><span>锁屏</span>
      </button>
      <button class="quick-btn" @click="quickAction('充值')">
        <span class="quick-icon">⚡</span><span>充值</span>
      </button>
      <button class="quick-btn" @click="quickAction('启动游戏')">
        <span class="quick-icon">🎮</span><span>游戏</span>
      </button>
      <button class="quick-btn" @click="quickAction('点餐')">
        <span class="quick-icon">🍜</span><span>点餐</span>
      </button>
      <button class="quick-btn" @click="quickAction('查询状态')">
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
  align-items: center;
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

input {
  flex: 1;
  border: 1.5px solid #ebebeb;
  border-radius: 22px;
  padding: 9px 16px;
  font-size: 14px;
  color: #333;
  outline: none;
  background: #fafafa;
  transition: border-color 0.2s, background 0.2s;
  font-family: inherit;
}

input:focus {
  border-color: #6c63ff;
  background: #fff;
}

input::placeholder { color: #bbb; }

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
</style>
