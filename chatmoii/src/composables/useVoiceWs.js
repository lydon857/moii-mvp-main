/**
 * useVoiceWs.js — WebSocket 语音对话客户端 + HTTP 降级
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
 *
 * HTTP 降级：WS 重连 MAX_RECONNECT 次失败后，自动 fallback 到
 *   POST /v1/chat-messages（纯文字，无语音）
 */

import { ref } from 'vue'

// ── 响应式状态（全局单例）─────────────────────────────────
export const wsState = ref('disconnected')   // disconnected | connecting | connected
export const agentState = ref('listening')   // listening | thinking | speaking | interrupted
export const conversationId = ref('')
export const httpFallback = ref(false)       // true = WS 连不上，已降级到 HTTP

// ── 重连配置 ──────────────────────────────────────────────
const MAX_RECONNECT = 3          // 最多重连次数
const BASE_BACKOFF_MS = 2000     // 初始退避 2s
const MAX_BACKOFF_MS = 30000     // 最大退避 30s
let reconnectCount = 0           // 当前重连计数

// ── 内部变量 ──────────────────────────────────────────────
let ws = null
let audioBuf = []
let audioMime = 'audio/mpeg'
let currentAudio = null
let pingTimer = null
let pongTimeout = null
let closedByUser = false   // 用户主动关闭，阻止自动重连
let reconnectTimer = null  // 自动重连定时器
let httpConversationId = '' // HTTP 降级模式下的 conversation_id

// ── 回调列表 ──────────────────────────────────────────────
let _cbs = {
  agentText: [],
  agentAudio: [],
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
    // Qt 环境外（Chrome 开发模式）：从 .env 变量兜底
    _cfg = {
      apiBaseUrl: import.meta.env.VITE_API_BASE_URL || '',
      apiToken: import.meta.env.VITE_API_TOKEN || '',
      siteId: import.meta.env.VITE_SITE_ID || '',
      machineNo: import.meta.env.VITE_MACHINE_NO || '',
    }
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
    // 开发模式下走 Vite 代理（ws://localhost:5173/v1/...）
    // Qt 模式下直连后端（ws://192.168.0.66:8100/v1/...）
    const isDev = !window.qt && location.port === '5173'
    const baseUrl = isDev ? '' : (cfg.apiBaseUrl || '')
    let wsBase = isDev
      ? `ws://${location.host}`
      : baseUrl.replace(/^http/, 'ws')
    // 兜底：确保有 ws:// 前缀
    if (wsBase && !wsBase.startsWith('ws://') && !wsBase.startsWith('wss://')) {
      wsBase = 'ws://' + wsBase
    }

    // machineNo 为空时用 Qt bridge 的 computerName 兜底
    let machineNo = cfg.machineNo || ''
    if (!machineNo && window.qtBridge?.getComputerName) {
      try {
        const name = window.qtBridge.getComputerName()
        // QWebChannel 方法返回 Promise
        machineNo = (name && typeof name.then === 'function') ? await name : (name || '')
      } catch {}
    }
    machineNo = machineNo || 'desktop-pet'

    const params = new URLSearchParams({
      token: cfg.apiToken || '',
      site_id: cfg.siteId || '',
      machine_no: machineNo,
    })

    closedByUser = false

    const wsUrl = `${wsBase}/v1/voice/stream?${params}`
    console.log('[VoiceWS] isDev:', isDev, 'baseUrl:', baseUrl, 'wsBase:', wsBase)
    console.log('[VoiceWS] connecting to:', wsUrl, `(attempt ${reconnectCount + 1}/${MAX_RECONNECT + 1})`)
    wsState.value = 'connecting'
    ws = new WebSocket(wsUrl)
    ws.binaryType = 'arraybuffer'

    ws.onopen = () => {
      wsState.value = 'connected'
      reconnectCount = 0       // 连上了，重置计数
      httpFallback.value = false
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
      // 用户主动关闭 / 1000 正常关闭 / 1008 鉴权失败 → 不重连
      if (closedByUser || ev.code === 1008 || ev.code === 1000) return

      reconnectCount++
      if (reconnectCount > MAX_RECONNECT) {
        // 超过最大重连次数，降级到 HTTP
        console.warn(`[VoiceWS] ${MAX_RECONNECT} 次重连均失败，降级到 HTTP 模式`)
        httpFallback.value = true
        fire('error', 'ws_fallback_http')
        return
      }
      // 指数退避重连
      const delay = Math.min(BASE_BACKOFF_MS * Math.pow(2, reconnectCount - 1), MAX_BACKOFF_MS)
      console.log(`[VoiceWS] ${delay}ms 后第 ${reconnectCount} 次重连...`)
      reconnectTimer = setTimeout(() => { reconnectTimer = null; connect() }, delay)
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

  // ── 音频（累积全部 BIN → agent_done 后生成 Blob URL 推给 UI）─────
  function flushAudio() {
    if (audioBuf.length === 0) return
    const blob = new Blob(audioBuf, { type: audioMime })
    const url = URL.createObjectURL(blob)
    audioBuf = []
    // 推给 UI 层展示播放器 + 自动播放（UI 层负责 revokeObjectURL）
    fire('agentAudio', url)
  }

  function stopCurrentAudio() {
    // 音频播放已移至 UI 层管理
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

  /**
   * HTTP 降级：POST /v1/chat-messages（纯文字，无 TTS）
   * 通过 fire 触发与 WS 相同的事件，UI 层无需区分来源
   */
  async function sendUserTextHttp(text) {
    if (!text?.trim()) return
    console.log('[VoiceWS-HTTP] → chat-messages:', text)

    const cfg = await getConfig()
    const isDev = !window.qt && location.port === '5173'
    let baseUrl = isDev ? '' : (cfg.apiBaseUrl || '')
    // 兜底：确保有 http:// 前缀
    if (baseUrl && !baseUrl.startsWith('http://') && !baseUrl.startsWith('https://')) {
      baseUrl = 'http://' + baseUrl
    }
    console.log('[VoiceWS-HTTP] baseUrl:', baseUrl)

    // machineNo
    let machineNo = cfg.machineNo || ''
    if (!machineNo && window.qtBridge?.getComputerName) {
      try {
        const name = window.qtBridge.getComputerName()
        machineNo = (name && typeof name.then === 'function') ? await name : (name || '')
      } catch {}
    }
    machineNo = machineNo || 'desktop-pet'

    // 模拟 WS 状态：thinking
    agentState.value = 'thinking'
    fire('stateChange', 'thinking')

    try {
      const res = await fetch(`${baseUrl}/v1/chat-messages`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${cfg.apiToken || ''}`,
        },
        body: JSON.stringify({
          query: text,
          inputs: {
            paper_id: machineNo,
            site_id: cfg.siteId || '',
            input_modality: 'voice',
          },
          conversation_id: httpConversationId || '',
          response_mode: 'blocking',
          user: machineNo,
        }),
      })

      if (!res.ok) {
        throw new Error(`HTTP ${res.status}: ${res.statusText}`)
      }

      const data = await res.json()
      const answer = data.answer || ''

      // 保存 conversation_id 用于多轮对话
      if (data.conversation_id) {
        httpConversationId = data.conversation_id
        conversationId.value = data.conversation_id
      }

      // 模拟 WS 事件流：agent_text → agent_done
      if (answer) {
        fire('agentText', answer)
      }
      agentState.value = 'listening'
      fire('stateChange', 'listening')
      fire('agentDone')

      console.log('[VoiceWS-HTTP] ← answer:', answer.substring(0, 50) + (answer.length > 50 ? '...' : ''))
    } catch (e) {
      console.error('[VoiceWS-HTTP] 请求失败:', e.message)
      agentState.value = 'listening'
      fire('stateChange', 'listening')
      fire('error', 'chat_failed')
    }
  }

  /**
   * 手动重试 WS 连接（用户点击重连按钮时调用）
   */
  function retryConnect() {
    reconnectCount = 0
    httpFallback.value = false
    clearTimeout(reconnectTimer)
    reconnectTimer = null
    if (ws) {
      ws.onclose = null
      ws.onerror = null
      try { ws.close() } catch {}
      ws = null
    }
    connect()
  }

  function interrupt() {
    stopCurrentAudio()
    if (ws?.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'interrupt' }))
      console.log('[VoiceWS] → interrupt')
    }
  }

  function close() {
    closedByUser = true
    clearTimeout(reconnectTimer)   // 清除挂起的重连定时器
    reconnectTimer = null
    stopPing()
    stopCurrentAudio()
    if (ws) {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'close' }))
      }
      ws.close()  // 正常发起 close 握手，onclose 回调仍在但不会重连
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
    httpFallback,
    // 方法
    connect,
    retryConnect,
    close,
    sendUserText,
    sendUserTextHttp,
    interrupt,
    stopCurrentAudio,
    // 事件
    on,
  }
}
