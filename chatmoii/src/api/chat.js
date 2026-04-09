/**
 * chat.js — Dify 流式对话 API 封装
 *
 * 对外暴露 streamChat()，调用方只需传入消息内容和回调，
 * 无需关心 SSE 解析、buffer 拼接等细节。
 */

import axios from 'axios'

// ── 配置 ──────────────────────────────────────────────
const BASE_URL = 'http://192.168.1.29/v1'
const API_KEY  = 'Bearer app-nwLIMXyVyvSVWlzahUQHvSrk'
const USER_ID  = 'abc-123'

/**
 * 发送流式对话请求（SSE）
 *
 * @param {object}   options
 * @param {string}   options.query          - 用户输入的文字
 * @param {string}   options.conversationId - 会话ID，空字符串表示新会话
 * @param {function} options.onChunk        - 每收到一段文字时触发 (answer, conversationId)
 * @param {function} options.onEnd          - 消息接收完毕时触发 (usage)
 * @param {function} options.onError        - 请求失败时触发 (err)
 */
export async function streamChat({ query, conversationId, onChunk, onEnd, onError }) {
  // buffer 用于记录已处理过的 responseText 长度，避免重复解析
  let buffer = ''

  try {
    await axios.post(
      `${BASE_URL}/chat-messages`,
      {
        inputs: {},
        query,
        response_mode: 'streaming',
        conversation_id: conversationId,
        user: USER_ID,
      },
      {
        headers: { Authorization: API_KEY },
        // responseType: 'text' 配合 onDownloadProgress 实现浏览器端流式读取
        responseType: 'text',
        onDownloadProgress(evt) {
          // 每次触发时取出新增的内容
          const raw      = evt.event?.target?.responseText || ''
          const newChunk = raw.slice(buffer.length)
          buffer         = raw

          // 按行解析 SSE 格式：每行格式为 "data: {...}"
          for (const line of newChunk.split('\n')) {
            if (!line.startsWith('data: ')) continue
            const str = line.slice(6).trim()
            if (!str || str === '[DONE]') continue

            try {
              const data = JSON.parse(str)

              // message 事件：AI 返回的文字片段
              if (data.event === 'message' && data.answer) {
                onChunk?.(data.answer, data.conversation_id)
              }

              // message_end 事件：本轮回复结束，携带 token 用量
              if (data.event === 'message_end') {
                onEnd?.(data.metadata?.usage)
              }
            } catch {
              // JSON 解析失败时静默忽略（可能是不完整的行）
            }
          }
        },
      }
    )
  } catch (err) {
    onError?.(err)
  }
}
