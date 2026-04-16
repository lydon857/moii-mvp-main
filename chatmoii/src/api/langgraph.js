import axios from 'axios'

// const BASE_URL = 'http://localhost:8100'
const BASE_URL = 'http://192.168.1.29:8100'
const TOKEN    = 'moii-token-2026'

const authHeader = () => ({ Authorization: `Bearer ${TOKEN}` })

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
      `${BASE_URL}/v1/chat-messages`,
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
  const { data } = await axios.post(
    `${BASE_URL}/v1/audio/transcribe`,
    audioBlob,
    { headers: { ...authHeader(), 'Content-Type': 'audio/webm' } }
  )
  return data
}
