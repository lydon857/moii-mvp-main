import axios from 'axios'

const BASE_URL = import.meta.env.VITE_API_BASE_URL
const TOKEN    = import.meta.env.VITE_API_TOKEN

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
