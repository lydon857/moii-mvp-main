/**
 * useXunfeiAsr.js — 讯飞实时语音转写大模型 WebSocket 客户端
 *
 * 新版接口文档：
 *   https://www.xfyun.cn/doc/spark/asr_llm/rtasr_llm.html
 *
 * 鉴权说明：
 *   密钥和 HMAC-SHA1 签名均在 Qt 端完成（ChatBridge::requestAsrUrl），
 *   前端通过 bridge.requestAsrUrl() 获取已签名的 WSS URL，密钥不暴露给浏览器。
 *
 * 生命周期：
 *   点击麦克风 → start() → 请求签名 URL → 连接 WS + 采集音频 + 发送
 *   再次点击   → stop()  → 发送 end 信号 → 等最终结果 → 断开 WS + 释放麦克风
 *   异常 / 超时 → cleanup() → 强制断开一切
 *
 * 计费说明：连接即计费，所以只在用户主动点击时才建连，停止后立即断开。
 */

import { ref } from 'vue'

// ── VAD 配置 ─────────────────────────────────────────────
const VAD_THRESHOLD    = 0.015     // RMS 能量阈值，低于此值视为静音（可根据环境调整）
const VAD_HOLD_MS      = 300       // 语音结束后保持发送的时间（ms），避免截断尾音
const SILENCE_STOP_MS  = 3000      // 持续静音超过此时间自动停止录音（省计费）

// ── 响应式状态 ───────────────────────────────────────────
export const asrState = ref('idle') // idle | recording | recognizing
export const asrText = ref('')      // 当前识别到的完整文本

/**
 * 从 Qt bridge 获取已签名的讯飞 ASR WebSocket URL
 * 通过 pushToJS("asrUrl", url) 信号接收，与 computerName 同一模式
 * @returns {Promise<string>} 签名后的 wss:// URL
 */
function getAsrUrlFromBridge() {
  return new Promise((resolve, reject) => {
    const bridge = window.qtBridge
    if (!bridge) {
      reject(new Error('bridge 不可用'))
      return
    }

    let settled = false
    const handler = (event, data) => {
      if (event !== 'asrUrl') return
      settled = true
      bridge.pushToJS.disconnect(handler)
      if (data) {
        resolve(data)
      } else {
        reject(new Error('讯飞配置缺失，请检查 config.json'))
      }
    }
    bridge.pushToJS.connect(handler)
    bridge.requestAsrUrl()

    // 超时兜底
    setTimeout(() => {
      if (!settled) {
        bridge.pushToJS.disconnect(handler)
        reject(new Error('requestAsrUrl 超时'))
      }
    }, 3000)
  })
}

export function useXunfeiAsr() {
  let ws = null
  let audioCtx = null
  let sourceNode = null
  let processorNode = null
  let mediaStream = null
  let pcmBuffer = new Int16Array(0)
  let sendTimer = null
  let finalizeTimer = null         // stop() 后等待最终结果的超时
  let sessionId = ''
  let stopping = false             // 防止 stop() 重入
  let _onResult = null
  let _onInterim = null
  let _onError = null
  let _onStart = null
  let _onEnd = null

  /**
   * 开始录音 + 实时识别
   * 仅在用户点击麦克风时调用
   */
  async function start(callbacks = {}) {
    // 防重入：如果上一次还没清理完，先强制清理
    if (asrState.value !== 'idle') {
      cleanup()
    }

    _onResult = callbacks.onResult || null
    _onInterim = callbacks.onInterim || null
    _onError = callbacks.onError || null
    _onStart = callbacks.onStart || null
    _onEnd = callbacks.onEnd || null

    sessionId = ''
    stopping = false
    asrText.value = ''
    pcmBuffer = new Int16Array(0)

    try {
      // 1. 先获取麦克风（失败则不建连，避免浪费计费）
      mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 16000,
          noiseSuppression: true,    // 浏览器原生降噪
          echoCancellation: true,    // 回声消除
          autoGainControl: true,     // 自动增益
        }
      })

      // 2. 从 Qt bridge 获取签名后的 WSS URL（密钥在 Qt 端，实时签名）
      const url = await getAsrUrlFromBridge()
      ws = new WebSocket(url)

      ws.onopen = () => {
        console.log('[XunfeiASR] connected')
        asrState.value = 'recording'
        _onStart?.()
        startAudioCapture()
      }

      ws.onmessage = (ev) => {
        console.log('[XunfeiASR] raw msg:', ev.data)
        try { handleMessage(JSON.parse(ev.data)) }
        catch (e) { console.warn('[XunfeiASR] bad message:', e) }
      }

      ws.onerror = () => {
        console.error('[XunfeiASR] connection error')
        _onError?.('讯飞连接失败')
        cleanup()
      }

      ws.onclose = (ev) => {
        console.log('[XunfeiASR] disconnected, code:', ev.code, 'reason:', ev.reason)
        // 如果是 stop() 流程中 WS 被服务端关闭，走 finalize
        if (asrState.value !== 'idle') {
          finalize()
        }
      }
    } catch (err) {
      console.error('[XunfeiASR] start error:', err)
      _onError?.(err.name === 'NotAllowedError' ? '麦克风权限被拒绝' : `录音失败: ${err.message}`)
      cleanup()
    }
  }

  let lastVoiceTime = 0  // 上次检测到语音的时间戳

  /**
   * 计算 float32 音频帧的 RMS 能量
   */
  function calcRMS(float32) {
    let sum = 0
    for (let i = 0; i < float32.length; i++) {
      sum += float32[i] * float32[i]
    }
    return Math.sqrt(sum / float32.length)
  }

  /**
   * 启动音频采集 + VAD + 定时发送
   */
  function startAudioCapture() {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 })
    sourceNode = audioCtx.createMediaStreamSource(mediaStream)
    processorNode = audioCtx.createScriptProcessor(4096, 1, 1)
    lastVoiceTime = Date.now()  // 初始给一个起始值，确保开头几帧能通过

    processorNode.onaudioprocess = (e) => {
      if (asrState.value !== 'recording') return
      const float32 = e.inputBuffer.getChannelData(0)

      // ── VAD：能量检测 ──
      const rms = calcRMS(float32)
      const now = Date.now()

      if (rms >= VAD_THRESHOLD) {
        // 检测到语音
        lastVoiceTime = now
      } else if (now - lastVoiceTime > VAD_HOLD_MS) {
        // 静音超过 hold time → 不入缓冲区，跳过这帧
        // 持续静音超过 SILENCE_STOP_MS → 自动停止录音，节省讯飞计费
        if (now - lastVoiceTime > SILENCE_STOP_MS) {
          console.log('[XunfeiASR] 静音超过', SILENCE_STOP_MS, 'ms，自动停止录音')
          stop()
        }
        return
      }
      // hold time 内的静音帧仍然发送，避免截断尾音

      const int16 = new Int16Array(float32.length)
      for (let i = 0; i < float32.length; i++) {
        const s = Math.max(-1, Math.min(1, float32[i]))
        int16[i] = s < 0 ? s * 0x8000 : s * 0x7FFF
      }
      const merged = new Int16Array(pcmBuffer.length + int16.length)
      merged.set(pcmBuffer)
      merged.set(int16, pcmBuffer.length)
      pcmBuffer = merged
    }

    sourceNode.connect(processorNode)
    processorNode.connect(audioCtx.destination)

    // 每 40ms 发送 1280 字节（640 个 Int16 样本 = 40ms @ 16kHz）
    const FRAME_SIZE = 640
    sendTimer = setInterval(() => {
      if (!ws || ws.readyState !== WebSocket.OPEN) return
      while (pcmBuffer.length >= FRAME_SIZE) {
        const frame = pcmBuffer.slice(0, FRAME_SIZE)
        pcmBuffer = pcmBuffer.slice(FRAME_SIZE)
        ws.send(frame.buffer)
      }
    }, 40)
  }

  /**
   * 处理讯飞返回消息
   *
   * 实际格式：
   *   started: { msg_type: "action", data: { action: "started", sessionId: "..." } }
   *   result:  { msg_type: "result", data: { seg_id, cn: { st: { rt, type } }, ls } }
   *   error:   { msg_type: "error", data: { ... } }
   */
  function handleMessage(msg) {
    const msgType = msg.msg_type

    // ── action 类消息（started 等）──
    if (msgType === 'action') {
      const action = msg.data?.action
      if (action === 'started') {
        sessionId = msg.data?.sessionId || ''
        console.log('[XunfeiASR] session:', sessionId)
      }
      return
    }

    // ── error ──
    if (msgType === 'error') {
      const errMsg = msg.data?.desc || msg.data?.message || JSON.stringify(msg.data)
      console.error('[XunfeiASR] error:', errMsg)
      _onError?.(`识别错误: ${errMsg}`)
      cleanup()
      return
    }

    // ── result（ASR 识别结果）──
    if (msgType !== 'result') return

    const data = msg.data
    if (!data?.cn?.st) return

    const st = data.cn.st
    const isConfirmed = st.type === '0'  // 0=确定结果, 1=中间结果

    // 拼接当前句文字（跳过顺滑词 wp='s'）
    let segText = ''
    for (const rt of (st.rt || [])) {
      for (const w of (rt.ws || [])) {
        for (const cw of w.cw) {
          if (cw.wp !== 's') segText += cw.w
        }
      }
    }

    // 每个新 seg_id 是同一段语音的渐进式结果（包含之前内容），直接覆盖
    asrText.value = segText
    _onInterim?.(segText)

    // ls=true → 最后一个片段，识别结束
    if (data.ls === true) {
      console.log('[XunfeiASR] final:', segText)
      finalize()
    }
  }

  /**
   * 用户点击停止 → 停采集 → 发剩余数据 + end 信号 → 等最终结果 → 断开
   */
  function stop() {
    if (asrState.value === 'idle' || stopping) return
    stopping = true
    asrState.value = 'recognizing'

    // 1. 立即停止音频采集和麦克风
    stopAudioCapture()

    // 2. 发送剩余缓冲 + end 信号
    if (ws && ws.readyState === WebSocket.OPEN) {
      if (pcmBuffer.length > 0) {
        ws.send(pcmBuffer.buffer)
        pcmBuffer = new Int16Array(0)
      }
      const endMsg = { end: true }
      if (sessionId) endMsg.sessionId = sessionId
      ws.send(JSON.stringify(endMsg))
      console.log('[XunfeiASR] end signal sent')
    } else {
      // WS 已断开，直接结束
      finalize()
      return
    }

    // 3. 超时兜底：2 秒内没收到最终结果就强制关闭
    finalizeTimer = setTimeout(() => {
      if (asrState.value !== 'idle') {
        console.warn('[XunfeiASR] finalize timeout, force cleanup')
        finalize()
      }
    }, 2000)
  }

  /**
   * 输出最终结果 + 彻底断开连接
   */
  function finalize() {
    clearTimeout(finalizeTimer)
    finalizeTimer = null

    const finalText = asrText.value
    asrState.value = 'idle'
    stopping = false

    // 彻底关闭 WS 连接
    closeWs()
    releaseAudio()

    _onResult?.(finalText)
    _onEnd?.()

    // 清空回调引用，防止泄漏
    _onResult = null
    _onInterim = null
    _onError = null
    _onStart = null
    _onEnd = null
  }

  /**
   * 停止音频采集（麦克风 + AudioContext）
   */
  function stopAudioCapture() {
    clearInterval(sendTimer)
    sendTimer = null
    try { processorNode?.disconnect() } catch {}
    try { sourceNode?.disconnect() } catch {}
    processorNode = null
    sourceNode = null
    // 立即释放麦克风
    mediaStream?.getTracks().forEach(t => t.stop())
    mediaStream = null
    audioCtx?.close().catch(() => {})
    audioCtx = null
  }

  /**
   * 关闭 WebSocket 连接
   */
  function closeWs() {
    if (!ws) return
    ws.onopen = null
    ws.onmessage = null
    ws.onerror = null
    ws.onclose = null  // 避免触发重复回调
    if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
      ws.close()
    }
    ws = null
    console.log('[XunfeiASR] ws closed & cleaned')
  }

  /**
   * 释放音频资源
   */
  function releaseAudio() {
    stopAudioCapture()
    pcmBuffer = new Int16Array(0)
  }

  /**
   * 外部强制清理（组件卸载、异常等）
   */
  function cleanup() {
    clearTimeout(finalizeTimer)
    finalizeTimer = null
    stopping = false
    closeWs()
    releaseAudio()
    sessionId = ''
    asrState.value = 'idle'
    asrText.value = ''
    _onResult = null
    _onInterim = null
    _onError = null
    _onStart = null
    _onEnd = null
  }

  return {
    asrState,
    asrText,
    start,
    stop,
    cleanup,
  }
}
