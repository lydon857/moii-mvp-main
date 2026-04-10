/**
 * useRecorder.js — 跨平台录音组合式函数
 *
 * 平台策略：
 *   Qt WebEngine  → 浏览器 MediaRecorder 录音，JS 侧转 MP3
 *   iOS           → 调用原生桥 webkit.messageHandlers，原生录音后回传文件
 *   Android       → 调用注入的 window.Android Java 桥，原生录音后回传文件
 */

import lamejs from 'lamejs'

// ── 平台检测 ──────────────────────────────────────────────
const ua = navigator.userAgent

export const platform = (() => {
  if (/QtWebEngine/i.test(ua))                          return 'qt'
  if (/iPhone|iPad|iPod/i.test(ua))                     return 'ios'
  if (/Android/i.test(ua))                              return 'android'
  return 'web'  // 普通浏览器，走和 Qt 相同的 MediaRecorder 路径
})()

// ── WebM → MP3 转码（Qt / web 使用）─────────────────────
async function convertToMp3(webmBlob) {
  const arrayBuffer = await webmBlob.arrayBuffer()
  const audioCtx = new AudioContext()
  const audioBuffer = await audioCtx.decodeAudioData(arrayBuffer)
  audioCtx.close()

  const numChannels = Math.min(audioBuffer.numberOfChannels, 2)
  const sampleRate = audioBuffer.sampleRate
  const mp3Encoder = new lamejs.Mp3Encoder(numChannels, sampleRate, 128)
  const mp3Data = []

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
    const lChunk = left.subarray(i, i + blockSize)
    const rChunk = right.subarray(i, i + blockSize)
    const encoded = numChannels > 1
      ? mp3Encoder.encodeBuffer(lChunk, rChunk)
      : mp3Encoder.encodeBuffer(lChunk)
    if (encoded.length > 0) mp3Data.push(encoded)
  }

  const flushed = mp3Encoder.flush()
  if (flushed.length > 0) mp3Data.push(flushed)

  return new Blob(mp3Data, { type: 'audio/mp3' })
}

// ── Qt / Web：MediaRecorder 录音 ─────────────────────────
function createBrowserRecorder({ onStart, onStop, onError, maxSeconds = 60 }) {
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
      mediaRecorder.onstop = async () => {
        stream.getTracks().forEach(t => t.stop())
        clearInterval(timer)
        const webmBlob = new Blob(audioChunks, { type: mimeType })
        let finalBlob = webmBlob
        try {
          finalBlob = await convertToMp3(webmBlob)
        } catch (e) {
          console.warn('MP3 转码失败，回退 WebM:', e)
        }
        onStop(seconds || 1, finalBlob)
      }

      mediaRecorder.start()
      onStart?.()

      timer = setInterval(() => {
        seconds++
        if (seconds >= maxSeconds) stop()
      }, 1000)
    } catch (err) {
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
export function useRecorder(callbacks) {
  if (platform === 'ios')     return createIOSRecorder(callbacks)
  if (platform === 'android') return createAndroidRecorder(callbacks)
  return createBrowserRecorder(callbacks)  // qt / web
}
