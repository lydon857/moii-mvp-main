/**
 * useVoiceWs.js — WebSocket 语音对话客户端
 *
 * 协议：langgraph-server v8  ws://<server>/v1/voice/stream
 *
 * 上行（JSON 文本帧）：
 *   user_text  { text }        端侧 STT / 键盘输入
 *   interrupt                  打断 TTS
 *   ping                       心跳（30s）
 *   close                      主动断开
 *
 * 下行：
 *   ready       { conversation_id }
 *   agent_state { new: listening|thinking|speaking|interrupted }
 *   agent_text  { text }       LLM 完整回复（先上屏）
 *   agent_audio_meta { content_type }
 *   <binary>                   mp3 chunk，累积后一次性播
 *   agent_done                 本轮 TTS 全部下完
 *   pong                       心跳回应
 *   error       { reason }
 */

import { ref } from 'vue'

// ── 响应式状态（全局单例）─────────────────────────────────
export const wsState = ref('disconnected')   // disconnected | connecting | connected
export const agentState = ref('listening')   // listening | thinking | speaking | interrupted
export const conversationId = ref('')

// ── 内部变量 ──────────────────────────────────────────────
let ws = null
let audioBuf = []
let audioMime = 'audio/mpeg'
let currentAudio = null
let pingTimer = null
let pongTimeout = null
let reconnectArgs = null   // 保存连接参数，断线重连用

// ── 回调列表 ──────────────────────────────────────────────
let _cbs = {
  agentText: [],
  agentDone: [],
  stateChange: [],
  error: [],
  ready: [],
}

function fire(name, ...args) {
  _cbs[name]?.forEach(fn => fn(...args))
}

// ── 获取 /api/config ──────────────────────────────────────
let _cfg = null
async function getConfig() {
  if (_cfg) return _cfg
  try {
    const res = await fetch('/api/config')
    _cfg = await res.json()
  } catch {
    _cfg = { apiBaseUrl: '', apiToken: '', siteId: '', machineNo: '' }
  }
  return _cfg
}

// ── 公开 API ──────────────────────────────────────────────
export function useVoiceWs() {

  /**
   * 建立 WS 连接（对话页打开时调用一次）
   */
  async function connect() {
    if (ws && ws.readyState <= WebSocket.OPEN) return // 已连接或正在连接

    const cfg = await getConfig()
    const baseUrl = cfg.apiBaseUrl || ''
    // http(s)://... → ws(s)://...
    const wsBase = baseUrl.replace(/^http/, 'ws')

    // machineNo 为空时用 Qt bridge 的 computerName 兜底
    let machineNo = cfg.machineNo || ''
    if (!machineNo && window.qtBridge?.getComputerName) {
      try { machineNo = window.qtBridge.getComputerName() } catch {}
    }
    machineNo = machineNo || 'desktop-pet'

    const params = new URLSearchParams({
      token: cfg.apiToken || '',
      site_id: cfg.siteId || '',
      machine_no: machineNo,
    })

    reconnectArgs = null // 重连时重新走 connect()

    wsState.value = 'connecting'
    ws = new WebSocket(`${wsBase}/v1/voice/stream?${params}`)
    ws.binaryType = 'arraybuffer'

    ws.onopen = () => {
      wsState.value = 'connected'
      console.log('[VoiceWS] connected')
      startPing()
    }

    ws.onmessage = (ev) => {
      if (typeof ev.data === 'string') {
        try { handleJson(JSON.parse(ev.data)) } catch (e) {
          console.warn('[VoiceWS] bad JSON:', e)
        }
      } else {
        // 二进制帧 → 累积 mp3 chunk
        audioBuf.push(new Uint8Array(ev.data))
      }
    }

    ws.onclose = (ev) => {
      console.log('[VoiceWS] closed', ev.code, ev.reason)
      wsState.value = 'disconnected'
      stopPing()
      // 1006 网络断 → 自动重连；1008 鉴权失败 → 停手
      if (ev.code !== 1008 && ev.code !== 1000) {
        setTimeout(() => connect(), 2000)
      }
    }

    ws.onerror = (ev) => {
      console.warn('[VoiceWS] error', ev)
    }
  }

  /**
   * 处理下行 JSON 文本帧
   */
  function handleJson(msg) {
    switch (msg.type) {
      case 'ready':
        conversationId.value = msg.conversation_id || ''
        console.log('[VoiceWS] ready, conv =', conversationId.value)
        fire('ready', conversationId.value)
        break

      case 'agent_state':
        agentState.value = msg.new || 'listening'
        fire('stateChange', agentState.value)
        break

      case 'agent_text':
        fire('agentText', msg.text || '')
        break

      case 'agent_audio_meta':
        audioMime = msg.content_type || 'audio/mpeg'
        audioBuf = []
        stopCurrentAudio()
        break

      case 'agent_done':
        flushAudio()
        fire('agentDone')
        break

      case 'pong':
        clearTimeout(pongTimeout)
        break

      case 'error':
        console.warn('[VoiceWS] server error:', msg.reason)
        fire('error', msg.reason || 'unknown')
        break

      default:
        console.log('[VoiceWS] unknown msg type:', msg.type)
    }
  }

  // ── 音频播放（累积全部 BIN → agent_done 后一次性播）─────
  function flushAudio() {
    if (audioBuf.length === 0) return
    const blob = new Blob(audioBuf, { type: audioMime })
    const url = URL.createObjectURL(blob)
    const a = new Audio(url)
    a.onended = () => {
      URL.revokeObjectURL(url)
      currentAudio = null
    }
    a.onerror = () => {
      console.warn('[VoiceWS] audio decode error')
      URL.revokeObjectURL(url)
      currentAudio = null
    }
    currentAudio = a
    a.play().catch(e => console.warn('[VoiceWS] autoplay blocked:', e.message))
    audioBuf = []
  }

  function stopCurrentAudio() {
    if (currentAudio) {
      try { currentAudio.pause() } catch {}
      currentAudio = null
    }
  }

  // ── 上行 ───────────────────────────────────────────────
  function sendUserText(text) {
    if (!text?.trim()) return
    if (ws?.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'user_text', text }))
      console.log('[VoiceWS] → user_text:', text)
    } else {
      console.warn('[VoiceWS] sendUserText: ws not open')
    }
  }

  function interrupt() {
    stopCurrentAudio()
    if (ws?.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'interrupt' }))
      console.log('[VoiceWS] → interrupt')
    }
  }

  function close() {
    stopPing()
    stopCurrentAudio()
    if (ws) {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'close' }))
      }
      ws.onclose = null // 阻止自动重连
      ws.close()
      ws = null
    }
    wsState.value = 'disconnected'
    agentState.value = 'listening'
    conversationId.value = ''
  }

  // ── 心跳 30s ping / 60s 无 pong 断开重连 ──────────────
  function startPing() {
    stopPing()
    pingTimer = setInterval(() => {
      if (ws?.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'ping' }))
        pongTimeout = setTimeout(() => {
          console.warn('[VoiceWS] pong timeout, reconnecting')
          ws?.close()
        }, 60000)
      }
    }, 30000)
  }

  function stopPing() {
    clearInterval(pingTimer)
    clearTimeout(pongTimeout)
    pingTimer = null
    pongTimeout = null
  }

  // ── 事件订阅 ───────────────────────────────────────────
  function on(name, cb) {
    if (_cbs[name]) _cbs[name].push(cb)
    return () => { _cbs[name] = _cbs[name].filter(fn => fn !== cb) }
  }

  return {
    // 响应式状态
    wsState,
    agentState,
    conversationId,
    // 方法
    connect,
    close,
    sendUserText,
    interrupt,
    stopCurrentAudio,
    // 事件
    on,
  }
}
