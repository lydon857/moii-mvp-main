/**
 * SSE 客户端 — 严格按 langgraph-server bot8p-api.md §5 解析
 * 关键修复：把 tool_call_result.data 暴露给 callback
 *           （prototype 里这个字段被丢掉，导致 widget 拿不到真数据）
 */

import type {
  ChatRequest,
  IntentEvent,
  ToolCallStartEvent,
  ToolCallResultEvent,
  DoneEvent,
} from '@/types/api'

export interface SSECallbacks {
  onIntent?: (e: IntentEvent) => void
  onToolCallStart?: (e: ToolCallStartEvent) => void
  onToolCallResult?: (e: ToolCallResultEvent) => void
  onToken?: (token: string) => void
  onDone?: (e: DoneEvent) => void
  onError?: (err: Error) => void
}

export interface ChatStreamConfig {
  baseUrl: string
  token: string
  operatorId: string
}

/**
 * 解析单帧事件。
 * SSE 帧格式：
 *   event: <name>
 *   data: <json>
 */
function parseEventBlock(block: string): { event: string; data: unknown } | null {
  const lines = block.split('\n')
  let event = 'message'
  let data = ''
  for (const line of lines) {
    if (line.startsWith('event: ')) event = line.slice(7).trim()
    else if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data: ')) data += line.slice(6)
    else if (line.startsWith('data:')) data += line.slice(5)
  }
  if (!data) return null
  try {
    return { event, data: JSON.parse(data) }
  } catch {
    return { event, data }
  }
}

export async function chatStream(
  req: ChatRequest,
  cfg: ChatStreamConfig,
  cb: SSECallbacks,
): Promise<void> {
  const url = `${cfg.baseUrl.replace(/\/$/, '')}/api/chat/stream`
  let res: Response
  try {
    res = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${cfg.token}`,
        'X-Operator-Id': cfg.operatorId || 'op-test',
      },
      body: JSON.stringify(req),
    })
  } catch (err: unknown) {
    cb.onError?.(err instanceof Error ? err : new Error(String(err)))
    return
  }

  if (!res.ok || !res.body) {
    cb.onError?.(new Error(`HTTP ${res.status}`))
    return
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buf = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })

    // 用空行分帧
    let idx: number
    while ((idx = buf.indexOf('\n\n')) >= 0) {
      const block = buf.slice(0, idx)
      buf = buf.slice(idx + 2)
      const parsed = parseEventBlock(block)
      if (!parsed) continue
      dispatch(parsed.event, parsed.data, cb)
    }
  }

  // 处理最后一帧
  if (buf.trim()) {
    const parsed = parseEventBlock(buf)
    if (parsed) dispatch(parsed.event, parsed.data, cb)
  }
}

function dispatch(event: string, data: unknown, cb: SSECallbacks): void {
  switch (event) {
    case 'intent':
      cb.onIntent?.(data as IntentEvent)
      break
    case 'tool_call_start':
      cb.onToolCallStart?.(data as ToolCallStartEvent)
      break
    case 'tool_call_result':
      cb.onToolCallResult?.(data as ToolCallResultEvent)
      break
    case 'token': {
      const t = (data as { token?: string })?.token ?? ''
      if (t) cb.onToken?.(t)
      break
    }
    case 'done':
      cb.onDone?.(data as DoneEvent)
      break
    default:
      // 未识别事件忽略
      break
  }
}
