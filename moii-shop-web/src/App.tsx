import { useEffect, useRef } from 'react'
import { Sidebar } from '@/components/layout/Sidebar'
import { Header } from '@/components/layout/Header'
import { MessageBubble } from '@/components/chat/MessageBubble'
import { QuickPhrases } from '@/components/chat/QuickPhrases'
import { InputArea } from '@/components/chat/InputArea'
import { AlertFeed } from '@/components/alerts/AlertFeed'
import { useChat, useConfig } from '@/store/chat'
import { chatStream } from '@/lib/sse'
import { mockChatStream } from '@/lib/mockStream'

export default function App() {
  const messages = useChat((s) => s.messages)
  const busy = useChat((s) => s.busy)
  const sessionId = useChat((s) => s.sessionId)
  const cfg = useConfig()

  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: 'smooth',
    })
  }, [messages])

  // 首次给一条欢迎引导
  useEffect(() => {
    if (messages.length === 0) {
      const id = useChat.getState().appendAssistantPlaceholder()
      useChat.setState((s) => ({
        messages: s.messages.map((m) =>
          m.id === id
            ? {
                ...m,
                status: 'done',
                text:
                  '早上好，店长。我是八哥——管营收、班次、会员、订单、库存五件事。\n直接问我"今天营业额多少"或者"实时上座率"，也可以点下面的常用问题。',
              }
            : m,
        ),
      }))
    }
  }, [messages.length])

  const handleSubmit = async (text: string) => {
    if (busy) return
    useChat.getState().appendUserMessage(text)
    const aid = useChat.getState().appendAssistantPlaceholder()
    useChat.setState({ busy: true })

    const callbacks = {
      onIntent: (e: Parameters<NonNullable<Parameters<typeof chatStream>[2]['onIntent']>>[0]) =>
        useChat.getState().applyIntent(aid, e),
      onToolCallStart: (e: Parameters<NonNullable<Parameters<typeof chatStream>[2]['onToolCallStart']>>[0]) =>
        useChat.getState().applyToolStart(aid, e),
      onToolCallResult: (e: Parameters<NonNullable<Parameters<typeof chatStream>[2]['onToolCallResult']>>[0]) =>
        useChat.getState().applyToolResult(aid, e),
      onToken: (tk: string) => useChat.getState().appendToken(aid, tk),
      onDone: (e: Parameters<NonNullable<Parameters<typeof chatStream>[2]['onDone']>>[0]) =>
        useChat.getState().applyDone(aid, e),
      onError: (err: Error) => useChat.getState().applyError(aid, err.message),
    }

    try {
      if (cfg.useMock) {
        await mockChatStream({ query: text, user_id: cfg.userId, session_id: sessionId }, callbacks)
      } else {
        await chatStream(
          { query: text, user_id: cfg.userId, session_id: sessionId },
          { baseUrl: cfg.baseUrl, token: cfg.token, operatorId: cfg.operatorId },
          callbacks,
        )
      }
    } catch (err) {
      useChat.getState().applyError(aid, (err as Error).message)
    } finally {
      useChat.setState({ busy: false })
    }
  }

  return (
    <div className="flex h-screen overflow-hidden" style={{ background: 'var(--paper)' }}>
      <Sidebar />
      <main className="flex-1 flex flex-col h-full min-w-0">
        <Header />
        <section
          ref={scrollRef}
          className="flex-1 overflow-y-auto px-6 py-8"
          style={{ background: 'var(--paper)' }}
        >
          <div className="max-w-[var(--layout-content-w)] mx-auto">
            <DateMarker />
            <AlertFeed cfg={{ baseUrl: cfg.baseUrl, token: cfg.token, operatorId: cfg.operatorId }} />
            {messages.map((m) => (
              <MessageBubble key={m.id} msg={m} />
            ))}
          </div>
        </section>
        <QuickPhrases disabled={busy} onPick={handleSubmit} />
        <InputArea disabled={busy} onSubmit={handleSubmit} />
      </main>
    </div>
  )
}

function DateMarker() {
  const today = new Date().toLocaleDateString('zh-CN', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    weekday: 'long',
  })
  return (
    <div
      className="mb-8 flex items-center gap-3"
      style={{ color: 'var(--ink-3)' }}
    >
      <span
        className="font-serif"
        style={{ fontSize: 13, letterSpacing: '0.04em' }}
      >
        {today}
      </span>
      <span
        className="flex-1"
        style={{ height: 1, background: 'var(--rule)' }}
      />
      <span className="mono uppercase text-[10px] tracking-[0.2em]">
        TODAY
      </span>
    </div>
  )
}
