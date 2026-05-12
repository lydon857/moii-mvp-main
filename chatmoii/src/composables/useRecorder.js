/**
 * useRecorder.js — 跨平台录音组合式函数
 *
 * 平台策略：
 *   Qt WebEngine  → AudioContext 采集 16kHz/mono/16-bit PCM，封装 WAV
 *   iOS           → 调用原生桥 webkit.messageHandlers，原生录音后回传文件
 *   Android       → 调用注入的 window.Android Java 桥，原生录音后回传文件
 *
 * 录音规格：
 *   采样率 16000 Hz | 单声道 | 16-bit PCM | 裸 PCM（无文件头）
 *   时长 1s–15s | 体积上限 4MB
 */

// ── 全局配置 ──────────────────────────────────────────────
export const MAX_RECORD_SECONDS = 15
export const MIN_RECORD_SECONDS = 1
const SAMPLE_RATE = 16000
const AUDIO_MAX_BYTES = 4 * 1024 * 1024 // 4MB

// ── VAD 静默检测配置 ─────────────────────────────────────
const SILENCE_THRESHOLD = 0.01  // RMS 低于此值视为静默
const SILENCE_DURATION  = 1.5   // 连续静默秒数后自动停止

// ── 平台检测 ──────────────────────────────────────────────
const ua = navigator.userAgent

export const platform = (() => {
  if (/QtWebEngine/i.test(ua))                          return 'qt'
  if (/iPhone|iPad|iPod/i.test(ua))                     return 'ios'
  if (/Android/i.test(ua))                              return 'android'
  return 'web'  // 普通浏览器，走和 Qt 相同的 AudioContext 路径
})()

// ── 裸 PCM 编码工具 ─────────────────────────────────────
/**
 * 将 Float32Array PCM 样本编码为 16-bit signed little-endian 裸 PCM Blob
 */
function encodePcm(samples) {
  const buffer = new ArrayBuffer(samples.length * 2)
  const view = new DataView(buffer)
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]))
    view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true)
  }
  return new Blob([buffer], { type: 'audio/pcm' })
}

// ── Qt / Web：AudioContext PCM 录音 ─────────────────────
function createBrowserRecorder({ onStart, onStop, onError, maxSeconds = MAX_RECORD_SECONDS }) {
  let audioCtx = null
  let sourceNode = null
  let processorNode = null
  let stream = null
  let pcmChunks = []
  let timer = null
  let seconds = 0
  let recording = false
  let silentStart = 0        // 静默起始时间戳（ms），0 表示非静默
  let hasSpoken = false      // 是否检测到过有效语音

  async function start() {
    pcmChunks = []
    seconds = 0
    recording = false
    silentStart = 0
    hasSpoken = false

    try {
      // 通知 Qt 用户主动发起录音，开启一次性授权窗口
      try {
        if (window.qtBridge && typeof window.qtBridge.sendData === 'function') {
          window.qtBridge.sendData(JSON.stringify({ type: 4 }))
        }
      } catch {}

      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: SAMPLE_RATE,
        },
      })

      // 创建 AudioContext，指定目标采样率
      audioCtx = new (window.AudioContext || window.webkitAudioContext)({
        sampleRate: SAMPLE_RATE,
      })

      sourceNode = audioCtx.createMediaStreamSource(stream)

      // ScriptProcessorNode 采集 PCM 数据（bufferSize 4096）
      processorNode = audioCtx.createScriptProcessor(4096, 1, 1)
      processorNode.onaudioprocess = (e) => {
        if (!recording) return
        const input = e.inputBuffer.getChannelData(0)
        pcmChunks.push(new Float32Array(input))

        // VAD：计算当前帧 RMS 能量
        let sum = 0
        for (let i = 0; i < input.length; i++) sum += input[i] * input[i]
        const rms = Math.sqrt(sum / input.length)

        if (rms >= SILENCE_THRESHOLD) {
          // 有声音 → 重置静默计时
          silentStart = 0
          hasSpoken = true
        } else if (hasSpoken) {
          // 说过话之后才开始计算静默（避免开头安静直接触发）
          const now = performance.now()
          if (!silentStart) {
            silentStart = now
          } else if (now - silentStart >= SILENCE_DURATION * 1000) {
            // 连续静默超过阈值，自动停止
            stop()
          }
        }
      }

      sourceNode.connect(processorNode)
      processorNode.connect(audioCtx.destination)

      recording = true
      onStart?.()

      timer = setInterval(() => {
        seconds++
        if (seconds >= maxSeconds) stop()
      }, 1000)
    } catch (err) {
      console.error('[useRecorder] getUserMedia error:', err.name, err.message)
      const msg = err.name === 'NotAllowedError' ? '麦克风权限被拒绝' : `录音失败: ${err.message}`
      onError?.(msg)
    }
  }

  function stop() {
    if (!recording) return
    recording = false
    clearInterval(timer)

    // 断开音频节点
    try { processorNode?.disconnect() } catch {}
    try { sourceNode?.disconnect() } catch {}
    stream?.getTracks().forEach(t => t.stop())

    // 通知 Qt 释放麦克风权限
    try {
      if (window.qtBridge && typeof window.qtBridge.sendData === 'function') {
        window.qtBridge.sendData(JSON.stringify({ type: 3 }))
      }
    } catch {}

    // 关闭 AudioContext
    audioCtx?.close().catch(() => {})

    // 合并 PCM 数据
    const totalLength = pcmChunks.reduce((sum, c) => sum + c.length, 0)
    const merged = new Float32Array(totalLength)
    let offset = 0
    for (const chunk of pcmChunks) {
      merged.set(chunk, offset)
      offset += chunk.length
    }

    // 用实际采样数计算真实时长（比 setInterval 的 seconds 更准确）
    const realDuration = totalLength / SAMPLE_RATE

    // 时长检查：不足 1s 的录音识别率差，跳过上传
    if (realDuration < MIN_RECORD_SECONDS) {
      // VAD 静默触发且没说过话 → 不算错误，静默回到空闲
      if (!hasSpoken) {
        onStop(0, null)
        return
      }
      onError?.('录音太短，请至少说 1 秒')
      return
    }

    // 编码裸 PCM
    const pcmBlob = encodePcm(merged)

    // 体积检查
    if (pcmBlob.size > AUDIO_MAX_BYTES) {
      onError?.('录音文件过大，请缩短录音时长')
      return
    }

    onStop(Math.round(realDuration), pcmBlob)
  }

  return { start, stop }
}

// ── iOS：webkit 消息桥 ────────────────────────────────────
/**
 * 原生侧调用约定：
 *   开始：webkit.messageHandlers.startRecording.postMessage({})
 *   停止：webkit.messageHandlers.stopRecording.postMessage({})
 *   回调：window.__onNativeRecordDone(base64, mimeType, durationSeconds)
 */
function createIOSRecorder({ onStart, onStop, onError }) {
  function start() {
    if (!window.webkit?.messageHandlers?.startRecording) {
      onError?.('iOS 桥未就绪')
      return
    }
    window.__onNativeRecordDone = (base64, mimeType, duration) => {
      const bytes = atob(base64)
      const buf = new Uint8Array(bytes.length)
      for (let i = 0; i < bytes.length; i++) buf[i] = bytes.charCodeAt(i)
      const blob = new Blob([buf], { type: mimeType || 'audio/wav' })
      onStop(duration || 1, blob)
    }
    window.webkit.messageHandlers.startRecording.postMessage({})
    onStart?.()
  }

  function stop() {
    window.webkit?.messageHandlers?.stopRecording?.postMessage({})
  }

  return { start, stop }
}

// ── Android：Java 注入桥 ──────────────────────────────────
/**
 * 原生侧调用约定：
 *   开始：window.Android.startRecording()
 *   停止：window.Android.stopRecording()
 *   回调：window.__onNativeRecordDone(base64, mimeType, durationSeconds)
 */
function createAndroidRecorder({ onStart, onStop, onError }) {
  function start() {
    if (!window.Android?.startRecording) {
      onError?.('Android 桥未就绪')
      return
    }
    window.__onNativeRecordDone = (base64, mimeType, duration) => {
      const bytes = atob(base64)
      const buf = new Uint8Array(bytes.length)
      for (let i = 0; i < bytes.length; i++) buf[i] = bytes.charCodeAt(i)
      const blob = new Blob([buf], { type: mimeType || 'audio/wav' })
      onStop(duration || 1, blob)
    }
    window.Android.startRecording()
    onStart?.()
  }

  function stop() {
    window.Android?.stopRecording?.()
  }

  return { start, stop }
}

// ── 统一工厂 ─────────────────────────────────────────────
export function useRecorder(callbacks) {
  if (platform === 'ios')     return createIOSRecorder(callbacks)
  if (platform === 'android') return createAndroidRecorder(callbacks)
  return createBrowserRecorder(callbacks)  // qt / web
}
