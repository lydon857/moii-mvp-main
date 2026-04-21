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

// ── Qt / Web：MediaRecorder 录音 ─────────────────────────
function createBrowserRecorder({ onStart, onStop, onError, maxSeconds = MAX_RECORD_SECONDS }) {
  let mediaRecorder = null
  let audioChunks = []
  let timer = null
  let seconds = 0

  async function start() {
    audioChunks = []
    seconds = 0
    try {
      // P2: 通知 Qt 用户主动发起录音，开启一次性授权窗口
      try {
        if (window.qtBridge && typeof window.qtBridge.sendData === 'function') {
          window.qtBridge.sendData(JSON.stringify({ type: 4 }))
        }
      } catch {}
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
        // P2: 通知 Qt 释放麦克风权限（type=3）
        try {
          if (window.qtBridge && typeof window.qtBridge.sendData === 'function') {
            window.qtBridge.sendData(JSON.stringify({ type: 3 }))
          }
        } catch {}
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
export function useRecorder(callbacks) {
  if (platform === 'ios')     return createIOSRecorder(callbacks)
  if (platform === 'android') return createAndroidRecorder(callbacks)
  return createBrowserRecorder(callbacks)  // qt / web
}
