import { useState, useRef, KeyboardEvent } from 'react'
import { ArrowUpRight } from 'lucide-react'
import { cn } from '@/lib/utils'

interface InputAreaProps {
  disabled?: boolean
  onSubmit: (text: string) => void
}

export function InputArea({ disabled, onSubmit }: InputAreaProps) {
  const [text, setText] = useState('')
  const ref = useRef<HTMLTextAreaElement>(null)

  const submit = () => {
    const v = text.trim()
    if (!v || disabled) return
    onSubmit(v)
    setText('')
    ref.current?.focus()
  }

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <div
      className="px-6 py-4 shrink-0"
      style={{
        background: 'var(--paper)',
        borderTop: '1px solid var(--rule)',
      }}
    >
      <div className="max-w-[var(--layout-content-w)] mx-auto">
        <div
          className={cn(
            'flex items-end gap-3 px-3 py-2.5 transition-colors',
          )}
          style={{
            background: 'var(--paper-2)',
            border: '1px solid var(--rule)',
            borderRadius: 'var(--radius-sm)',
          }}
        >
          <span
            className="mono uppercase text-[10px] tracking-[0.18em] mt-1.5 shrink-0 select-none"
            style={{ color: 'var(--amber)' }}
          >
            ▸
          </span>
          <textarea
            ref={ref}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKey}
            disabled={disabled}
            rows={1}
            placeholder="问八哥任何门店运营问题⋯ 例：今天营业额多少 / 实时上座率 / 最近订单"
            className="flex-1 bg-transparent outline-none resize-none text-ink placeholder:text-ink-3 leading-relaxed"
            style={{
              fontSize: 'var(--text-body)',
              minHeight: 24,
              maxHeight: 160,
              fontFamily: 'var(--font-sans)',
            }}
          />
          <button
            onClick={submit}
            disabled={disabled || !text.trim()}
            className={cn(
              'shrink-0 flex items-center justify-center transition-all',
              'mono uppercase text-[10px] tracking-[0.18em]',
            )}
            style={{
              padding: '6px 10px',
              background: text.trim() && !disabled ? 'var(--amber)' : 'var(--paper-3)',
              color: text.trim() && !disabled ? 'var(--paper)' : 'var(--ink-3)',
              borderRadius: 'var(--radius-xs)',
              border: 'none',
              fontWeight: 700,
              cursor: disabled || !text.trim() ? 'not-allowed' : 'pointer',
            }}
          >
            send
            <ArrowUpRight size={12} className="ml-1" />
          </button>
        </div>
        <div className="mt-2 flex items-center justify-between text-[10px] text-ink-3 mono uppercase tracking-[0.18em]">
          <span>enter 发送 · shift+enter 换行</span>
          <span>bot8p · v0.1.0</span>
        </div>
      </div>
    </div>
  )
}
