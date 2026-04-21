/**
 * langgraph.js — LangGraph Server v0.2 API 封装
 *
 * 覆盖 chatmoii 桌宠场景所需接口：
 *   streamChat()        流式对话（SSE）
 *   flushConversation() 会话结束 → 触发记忆提炼
 *   getHistory()        拉取会话历史（支持分页）
 *   transcribeAudio()   语音 → 文字（PR #59 合入后可用）
 *
 * 服务地址 / Token 统一由 src/config/endpoints.js 管理，
 * 修改地址请调用 setConfig() 或直接编辑 .env.local。
 */

import axios from 'axios'
import { config } from '@/config/endpoints'

function authHeader() {
  return { Authorization: `Bearer ${config.token}` }
}

// ── 1. streamChat — 流式对话 ──────────────────────────────────────
/**
 * @param {object}           options
 * @param {string}           options.query           用户输入的文字
 * @param {string}           options.conversationId  会话 ID，空字符串 = 新会话
 * @param {string}           options.paperId         会员卡号（仓内主键，非 user_id）
 * @param {string}           options.siteId          门店 ID，⚠️ 强烈推荐传，W4 后可能变 400
 * @param {string}           [options.machineId]     机器号（故障排查/游戏推荐用）
 * @param {'text'|'voice'}   [options.inputModality] 输入方式；voice 时后端自动压缩回复 ≤80 字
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
    await axios.post(
      `${config.baseUrl}/v1/chat-messages`,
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
        headers:      { ...authHeader(), 'Content-Type': 'application/json' },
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
 * 会话结束（用户离开 / 窗口关闭 / 超时）时调用，
 * 服务端从对话消息中抽取事实写入 memory_facts。
 *
 * @param {string} conversationId
 * @param {string} paperId          必填
 * @param {string} [siteId]         可选，服务端会自动从 user_sessions 补全
 * @returns {Promise<{facts_saved: number, merged: number}>}
 */
export async function flushConversation(conversationId, paperId, siteId = '') {
  const { data } = await axios.post(
    `${config.baseUrl}/v1/conversation/${conversationId}/flush`,
    { paper_id: paperId, site_id: siteId },
    { headers: authHeader() }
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
  const { data } = await axios.get(
    `${config.baseUrl}/v1/session/${sessionId}/history`,
    {
      params:  { limit, offset },
      headers: authHeader(),
    }
  )
  return data
}

// ── 4. synthesizeAudio — 文字转语音 ──────────────────────────────
/**
 * POST /v1/audio/synthesize
 * 将文字合成为语音，返回 MP3 Blob，可直接用 URL.createObjectURL 播放。
 *
 * @param {string} text  要朗读的文字
 * @returns {Promise<Blob>}  audio/mpeg Blob
 */
export async function synthesizeAudio(text) {
  const { data } = await axios.post(
    `${config.baseUrl}/v1/audio/synthesize`,
    { text },
    {
      headers:      { ...authHeader(), 'Content-Type': 'application/json' },
      responseType: 'blob',
    }
  )
  return data
}

// ── 5. transcribeAudio — 语音转文字 ──────────────────────────────
/**
 * ⚠️  状态：PR #59（feature/voice-proxy），待合入后生效。
 *         调用前先确认后端已部署该端点，否则返回 404。
 *
 * @param {Blob}   audioBlob  录音产出的 MP3 / WebM Blob
 * @param {string} [filename] 文件名，默认 recording.mp3
 * @returns {Promise<{text: string}>}
 */
export async function transcribeAudio(audioBlob) {
  const { data } = await axios.post(
    `${config.baseUrl}/v1/audio/transcribe`,
    audioBlob,
    { headers: { ...authHeader(), 'Content-Type': 'audio/webm' } }
  )
  return data
}
