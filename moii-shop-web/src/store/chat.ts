/**
 * 对话 store — Zustand
 *
 * 职责：
 * - 维护当前会话的消息列表
 * - 把 SSE 五种事件映射到消息状态变化
 * - 持久化 token / session_id / useMock 到 localStorage
 *
 * 关键：tool_call_result 的 data 字段会进入 ChatMessage.toolCalls[i].data，
 * widget 直接读这里渲染（修复 prototype 的真 bug）
 */

import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type {
  Intent,
  IntentEvent,
  ToolCallResultEvent,
  ToolCallStartEvent,
  ToolName,
  DoneEvent,
} from '@/types/api'
import { shortId } from '@/lib/utils'

export type MessageStatus = 'pending' | 'streaming' | 'done' | 'error'

export interface ToolCallRecord {
  tool: ToolName
  args: Record<string, unknown>
  startedAt: number
  finishedAt?: number
  success?: boolean
  error?: string | null
  /** 上游真实数据（信封 .data 部分） */
  data?: unknown
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  status: MessageStatus
  intent?: Intent
  fastPath?: boolean
  confidence?: number
  toolCalls: ToolCallRecord[]
  errorText?: string
  latencyMs?: number
  /** 客户端时间戳 */
  createdAt: number
}

// ── 配置存储（持久化） ───────────────────────────────────────

interface ConfigSlice {
  baseUrl: string
  token: string
  operatorId: string
  userId: string
  useMock: boolean
  setConfig: (patch: Partial<Omit<ConfigSlice, 'setConfig'>>) => void
}

export const useConfig = create<ConfigSlice>()(
  persist(
    (set) => ({
      // 走 vite dev proxy（vite.config.ts 已把 /api → :8200）
      baseUrl: '',
      token: 'testbot8p',
      operatorId: 'op-test',   // ⚠️ 仅本地默认；生产部署前由运维带外预置覆盖。配套发 X-Operator-Id
      userId: 'manager_1',
      useMock: false,
      setConfig: (patch) => set(patch),
    }),
    { name: 'bot8p:config' },
  ),
)

// ── 对话 store ─────────────────────────────────────────────

interface ChatState {
  sessionId: string
  messages: ChatMessage[]
  busy: boolean
  setSessionId: (id: string) => void
  setBusy: (b: boolean) => void
  appendUserMessage: (text: string) => string
  appendAssistantPlaceholder: () => string
  applyIntent: (id: string, e: IntentEvent) => void
  applyToolStart: (id: string, e: ToolCallStartEvent) => void
  applyToolResult: (id: string, e: ToolCallResultEvent) => void
  appendToken: (id: string, token: string) => void
  applyDone: (id: string, e: DoneEvent) => void
  applyError: (id: string, err: string) => void
  resetSession: () => void
}

const updateMessage = (
  list: ChatMessage[],
  id: string,
  patch: Partial<ChatMessage> | ((m: ChatMessage) => Partial<ChatMessage>),
): ChatMessage[] =>
  list.map((m) => {
    if (m.id !== id) return m
    const p = typeof patch === 'function' ? patch(m) : patch
    return { ...m, ...p }
  })

export const useChat = create<ChatState>()((set) => ({
  sessionId: '',
  messages: [],
  busy: false,

  setSessionId: (id) => set({ sessionId: id }),
  setBusy: (b) => set({ busy: b }),

  appendUserMessage: (text) => {
    const id = shortId('u')
    set((s) => ({
      messages: [
        ...s.messages,
        {
          id,
          role: 'user',
          text,
          status: 'done',
          toolCalls: [],
          createdAt: Date.now(),
        },
      ],
    }))
    return id
  },

  appendAssistantPlaceholder: () => {
    const id = shortId('a')
    set((s) => ({
      messages: [
        ...s.messages,
        {
          id,
          role: 'assistant',
          text: '',
          status: 'pending',
          toolCalls: [],
          createdAt: Date.now(),
        },
      ],
    }))
    return id
  },

  applyIntent: (id, e) =>
    set((s) => ({
      messages: updateMessage(s.messages, id, {
        intent: e.intent,
        confidence: e.confidence,
        fastPath: e.fast_path,
      }),
    })),

  applyToolStart: (id, e) =>
    set((s) => ({
      messages: updateMessage(s.messages, id, (m) => ({
        toolCalls: [
          ...m.toolCalls,
          { tool: e.tool, args: e.args, startedAt: Date.now() },
        ],
      })),
    })),

  applyToolResult: (id, e) =>
    set((s) => ({
      messages: updateMessage(s.messages, id, (m) => {
        // 从尾部往前找到第一个还没 finishedAt 的同名工具调用
        const idx = (() => {
          for (let i = m.toolCalls.length - 1; i >= 0; i--) {
            if (m.toolCalls[i].tool === e.tool && m.toolCalls[i].finishedAt === undefined) {
              return i
            }
          }
          return -1
        })()
        if (idx < 0) {
          // 没匹配到 start（通常不会），追加一条
          return {
            toolCalls: [
              ...m.toolCalls,
              {
                tool: e.tool,
                args: {},
                startedAt: Date.now(),
                finishedAt: Date.now(),
                success: e.success,
                error: e.error,
                data: e.data,
              },
            ],
          }
        }
        const updated = [...m.toolCalls]
        updated[idx] = {
          ...updated[idx],
          finishedAt: Date.now(),
          success: e.success,
          error: e.error,
          data: e.data,
        }
        return { toolCalls: updated }
      }),
    })),

  appendToken: (id, token) =>
    set((s) => ({
      messages: updateMessage(s.messages, id, (m) => ({
        text: m.text + token,
        status: 'streaming',
      })),
    })),

  applyDone: (id, e) => {
    if (e.session_id) set({ sessionId: e.session_id })
    set((s) => ({
      messages: updateMessage(s.messages, id, (m) => ({
        status: e.error ? 'error' : 'done',
        errorText: e.error || undefined,
        latencyMs: e.latency_ms,
        intent: e.intent ?? m.intent,
        fastPath: e.fast_path ?? m.fastPath,
      })),
    }))
  },

  applyError: (id, err) =>
    set((s) => ({
      messages: updateMessage(s.messages, id, {
        status: 'error',
        errorText: err,
      }),
    })),

  resetSession: () => set({ sessionId: '', messages: [] }),
}))
