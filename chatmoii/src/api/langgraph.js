import axios from 'axios'

// ── 运行时配置（从 Qt HTTP 服务器注入的 /api/config 获取）────
// 构建期不内联任何敏感值；Qt 在启动时从本地 config.json 读取并服务。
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

const authHeader = async () => {
  const { apiToken } = await getConfig()
  return { Authorization: `Bearer ${apiToken}` }
}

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
    const { apiBaseUrl } = await getConfig()
    await axios.post(
      `${apiBaseUrl}/v1/chat-messages`,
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
              if (data.event === 'message' && data.answer) onChunk?.(data.answer, data.conversation_id)
              if (data.event === 'message_end') onEnd?.(data.metadata?.usage)
            } catch {}
          }
        },
      }
    )
  } catch (err) {
    onError?.(err)
  }
}

export async function transcribeAudio(audioBlob) {
  const { apiBaseUrl } = await getConfig()
  const { data } = await axios.post(
    `${apiBaseUrl}/v1/audio/transcribe`,
    audioBlob,
    { headers: { ...(await authHeader()), 'Content-Type': 'audio/webm' } }
  )
  return data
}
