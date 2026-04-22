/**
 * langgraph.js — LangGraph Server v0.2 API 封装
 *
 * 服务地址和 Token 从 Qt HTTP 服务器注入的 /api/config 获取。
 * 构建期不内联任何敏感值；Qt 在启动时从本地 config.json 读取并服务。
 */

import axios from 'axios'

let _cfg = null

async function getConfig() {
  if (_cfg) return _cfg
  try {
    const res = await fetch('/api/config')
    _cfg = await res.json()
  } catch {
    _cfg = { apiBaseUrl: '', apiToken: '' }
  }
  return _cfg
}

async function authHeader() {
  const { apiToken } = await getConfig()
  return apiToken ? { Authorization: `Bearer ${apiToken}` } : {}
}

async function apiBaseUrl() {
  const { apiBaseUrl: baseUrl } = await getConfig()
  return baseUrl || ''
}

// ── 1. streamChat — 流式对话 ──────────────────────────────────────
/**
 * @param {object}           options
 * @param {string}           options.query           用户输入的文字
 * @param {string}           options.conversationId  会话 ID，空字符串 = 新会话
 * @param {string}           options.paperId         会员卡号（仓内主键，非 user_id）
 * @param {string}           options.siteId          门店 ID
 * @param {string}           [options.machineId]     机器号（故障排查/游戏推荐用）
 * @param {'text'|'voice'}   [options.inputModality] 输入方式；voice 时后端自动压缩回复
 * @param {function}         options.onChunk         (answer: string, conversationId: string) => void
 * @param {function}         options.onEnd           (usage: object) => void
 * @param {function}         options.onError         (err: Error) => void
 */
export async function streamChat({
  query,
  conversationId = '',
  paperId = '',
  siteId = '',
  machineId = '',
  inputModality = 'text',
  onChunk,
  onEnd,
  onError,
}) {
  let buffer = ''

  try {
    const baseUrl = await apiBaseUrl()
    await axios.post(
      `${baseUrl}/v1/chat-messages`,
      {
        query,
        conversation_id: conversationId,
        user: paperId || 'anonymous',
        response_mode: 'streaming',
        inputs: {
          paper_id:       paperId,
          site_id:        siteId,
          machine_id:     machineId,
          input_modality: inputModality,
        },
      },
      {
        headers:      { ...(await authHeader()), 'Content-Type': 'application/json' },
        responseType: 'text',
        onDownloadProgress(evt) {
          const raw      = evt.event?.target?.responseText || ''
          const newChunk = raw.slice(buffer.length)
          buffer         = raw

          for (const line of newChunk.split('\n')) {
            if (!line.startsWith('data: ')) continue
            const str = line.slice(6).trim()
            if (!str || str === '[DONE]') continue

            try {
              const data = JSON.parse(str)
              if (data.event === 'message' && data.answer) {
                onChunk?.(data.answer, data.conversation_id)
              }
              if (data.event === 'message_end') {
                onEnd?.(data.metadata?.usage)
              }
            } catch {
              // 不完整 JSON 行，静默忽略
            }
          }
        },
      }
    )
  } catch (err) {
    onError?.(err)
  }
}

// ── 2. flushConversation — 触发记忆提炼 ──────────────────────────
/**
 * 会话结束时调用，服务端从对话消息中抽取事实写入 memory_facts。
 *
 * @param {string} conversationId
 * @param {string} paperId
 * @param {string} [siteId]
 * @returns {Promise<{facts_saved: number, merged: number}>}
 */
export async function flushConversation(conversationId, paperId, siteId = '') {
  const baseUrl = await apiBaseUrl()
  const { data } = await axios.post(
    `${baseUrl}/v1/conversation/${conversationId}/flush`,
    { paper_id: paperId, site_id: siteId },
    { headers: await authHeader() }
  )
  return data
}

// ── 3. getHistory — 拉取会话历史（分页）─────────────────────────
/**
 * @param {string|number} sessionId
 * @param {number}        [limit=50]   1~200
 * @param {number}        [offset=0]
 * @returns {Promise<{messages: Array, count: number, limit: number, offset: number}>}
 */
export async function getHistory(sessionId, limit = 50, offset = 0) {
  const baseUrl = await apiBaseUrl()
  const { data } = await axios.get(
    `${baseUrl}/v1/session/${sessionId}/history`,
    {
      params:  { limit, offset },
      headers: await authHeader(),
    }
  )
  return data
}

// ── 4. synthesizeAudio — 文字转语音 ──────────────────────────────
/**
 * POST /v1/audio/synthesize
 * 将文字合成为语音，返回 MP3 Blob，可直接用 URL.createObjectURL 播放。
 *
 * @param {string} text
 * @returns {Promise<Blob>}
 */
export async function synthesizeAudio(text) {
  const baseUrl = await apiBaseUrl()
  const { data } = await axios.post(
    `${baseUrl}/v1/audio/synthesize`,
    { text },
    {
      headers:      { ...(await authHeader()), 'Content-Type': 'application/json' },
      responseType: 'blob',
    }
  )
  return data
}

// ── 5. transcribeAudio — 语音转文字 ──────────────────────────────
/**
 * @param {Blob} audioBlob 录音产出的 MP3 / WebM Blob
 * @returns {Promise<{text: string}>}
 */
export async function transcribeAudio(audioBlob) {
  const baseUrl = await apiBaseUrl()
  const { data } = await axios.post(
    `${baseUrl}/v1/audio/transcribe`,
    audioBlob,
    { headers: { ...(await authHeader()), 'Content-Type': 'audio/webm' } }
  )
  return data
}
