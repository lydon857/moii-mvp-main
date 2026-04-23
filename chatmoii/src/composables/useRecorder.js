/**
 * useRecorder.js — 跨平台录音组合式函数
 *
 * 平台策略：
 *   Qt WebEngine  → 浏览器 MediaRecorder 录音，输出 WebM/Opus
 *   iOS           → 调用原生桥 webkit.messageHandlers，原生录音后回传文件
 *   Android       → 调用注入的 window.Android Java 桥，原生录音后回传文件
 */

// ── 全局配置 ──────────────────────────────────────────────
/** 最长录音秒数，修改此处即可全局生效 */
export const MAX_RECORD_SECONDS = 30

// ── 平台检测 ──────────────────────────────────────────────
const ua = navigator.userAgent

export const platform = (() => {
  if (/QtWebEngine/i.test(ua))                          return 'qt'
  if (/iPhone|iPad|iPod/i.test(ua))                     return 'ios'
  if (/Android/i.test(ua))                              return 'android'
  return 'web'  // 普通浏览器，走和 Qt 相同的 MediaRecorder 路径
})()

// ── Qt：AudioContext 直接采集 PCM Int16 16kHz ────────────
// 输出 base64 编码的 PCM，不经过 WebM 编码，sherpa-onnx 可直接消费
function createQtPcmRecorder({ onStart, onStop, onError, maxSeconds = MAX_RECORD_SECONDS }) {
  let audioContext = null
  let sourceNode = null
  let processorNode = null
  let pcmChunks = []
  let stream = null
  let timer = null
  let seconds = 0

  async function start() {
    pcmChunks = []
    seconds = 0
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })

      // 尝试 16kHz 采样；若不支持则使用默认采样率后续重采样
      try {
        audioContext = new AudioContext({ sampleRate: 16000 })
      } catch {
        audioContext = new AudioContext()
      }
      const targetRate = 16000
      const nativeRate = audioContext.sampleRate

      sourceNode = audioContext.createMediaStreamSource(stream)
      processorNode = audioContext.createScriptProcessor(4096, 1, 1)

      processorNode.onaudioprocess = (e) => {
        let float32 = e.inputBuffer.getChannelData(0)

        // 需要重采样时（nativeRate != 16000）
        if (nativeRate !== targetRate) {
          const ratio = nativeRate / targetRate
          const newLen = Math.round(float32.length / ratio)
          const resampled = new Float32Array(newLen)
          for (let i = 0; i < newLen; i++) {
            resampled[i] = float32[Math.round(i * ratio)]
          }
          float32 = resampled
        }

        const int16 = new Int16Array(float32.length)
        for (let i = 0; i < float32.length; i++) {
          int16[i] = Math.max(-32768, Math.min(32767, float32[i] * 32768))
        }
        pcmChunks.push(new Uint8Array(int16.buffer))
      }

      sourceNode.connect(processorNode)
      processorNode.connect(audioContext.destination)

      onStart?.()

      timer = setInterval(() => {
        seconds++
        if (seconds >= maxSeconds) stop()
      }, 1000)
    } catch (err) {
      console.error('[useRecorder] Qt PCM recorder error:', err.name, err.message)
      const msg = err.name === 'NotAllowedError' ? '麦克风权限被拒绝' : `录音失败: ${err.message}`
      onError?.(msg)
    }
  }

  function stop() {
    clearInterval(timer)
    if (processorNode) { processorNode.disconnect(); processorNode = null }
    if (sourceNode)    { sourceNode.disconnect(); sourceNode = null }
    if (stream)        { stream.getTracks().forEach(t => t.stop()); stream = null }
    if (audioContext)  { audioContext.close(); audioContext = null }

    // 合并所有 PCM 块
    const totalLen = pcmChunks.reduce((s, c) => s + c.length, 0)
    const merged = new Uint8Array(totalLen)
    let offset = 0
    for (const chunk of pcmChunks) { merged.set(chunk, offset); offset += chunk.length }

    // 转 base64
    let binary = ''
    for (let i = 0; i < merged.length; i++) binary += String.fromCharCode(merged[i])
    const pcmBase64 = btoa(binary)

    // 通知 Qt 释放麦克风
    try {
      if (window.qtBridge && typeof window.qtBridge.sendData === 'function') {
        window.qtBridge.sendData(JSON.stringify({ type: 3 }))
      }
    } catch {}

    onStop(seconds || 1, null, pcmBase64)
  }

  return { start, stop }
}

// ── Web：MediaRecorder 录音（非 Qt 环境回退）─────────────
function createBrowserRecorder({ onStart, onStop, onError, maxSeconds = MAX_RECORD_SECONDS }) {
  let mediaRecorder = null
  let audioChunks = []
  let timer = null
  let seconds = 0

  async function start() {
    audioChunks = []
    seconds = 0
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : 'audio/webm'

      mediaRecorder = new MediaRecorder(stream, { mimeType })
      mediaRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) audioChunks.push(e.data)
      }
      mediaRecorder.onstop = () => {
        stream.getTracks().forEach(t => t.stop())
        clearInterval(timer)
        const blob = new Blob(audioChunks, { type: mimeType })
        onStop(seconds || 1, blob)
      }

      mediaRecorder.start()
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
    clearInterval(timer)
    mediaRecorder?.stop()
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
      const blob = new Blob([buf], { type: mimeType || 'audio/mp3' })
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
      const blob = new Blob([buf], { type: mimeType || 'audio/mp3' })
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
/**
 * @param {object} callbacks
 * @param {object} [options]
 * @param {Function} [options.getAsrMode] - 返回当前 asrMode (1=本地, 2=云端)，支持动态切换
 */
export function useRecorder(callbacks, options = {}) {
  if (platform === 'ios')     return createIOSRecorder(callbacks)
  if (platform === 'android') return createAndroidRecorder(callbacks)

  if (platform === 'qt') {
    // Qt 平台：根据 asrMode 动态选择录音器
    const pcmRecorder     = createQtPcmRecorder(callbacks)
    const browserRecorder = createBrowserRecorder(callbacks)
    return {
      start() {
        const mode = options.getAsrMode ? options.getAsrMode() : 1
        if (mode === 2) browserRecorder.start()
        else pcmRecorder.start()
      },
      stop() {
        // 两个都调 stop，只有正在录音的那个会生效
        pcmRecorder.stop()
        browserRecorder.stop()
      }
    }
  }

  return createBrowserRecorder(callbacks)  // web
}
