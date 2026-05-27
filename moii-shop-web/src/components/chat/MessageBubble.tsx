import type { ChatMessage, ToolCallRecord } from '@/store/chat'
import { cn, formatHHmm } from '@/lib/utils'
import { Mark } from '@/components/brand/Mark'
import { INTENT_LABEL, toolLabel } from '@/lib/intentMap'
import { Stanza } from './Stanza'
import { renderWidget } from '@/components/widgets'
import { Zap } from 'lucide-react'

interface MessageBubbleProps {
  msg: ChatMessage
}

export function MessageBubble({ msg }: MessageBubbleProps) {
  const isUser = msg.role === 'user'
  return (
    <div className="stanza-in mb-stanza" style={{ marginBottom: 'var(--space-stanza)' }}>
      {/* 头部：身份 + 时间 + 印章 */}
      <header className="flex items-center gap-3 mb-2">
        {isUser ? (
          <span
            className="font-serif font-bold"
            style={{ fontSize: 13, color: 'var(--ink-2)', letterSpacing: '0.04em' }}
          >
            店长
          </span>
        ) : (
          <span className="flex items-center gap-2 font-serif font-bold" style={{ fontSize: 13 }}>
            <Mark size={14} className="text-ink" />
            <span style={{ color: 'var(--ink)', letterSpacing: '0.04em' }}>八哥</span>
          </span>
        )}
        <time
          className="mono uppercase text-[10px] tracking-[0.2em]"
          style={{ color: 'var(--ink-3)' }}
        >
          {formatHHmm(new Date(msg.createdAt))}
        </time>
        {/* Fast Path 印章 */}
        {!isUser && msg.fastPath && (
          <FastPathStamp />
        )}
        {/* Intent 标签（已确定才显示） */}
        {!isUser && msg.intent && msg.status !== 'pending' && (
          <span
            className="mono uppercase text-[10px] tracking-[0.18em] px-1.5"
            style={{
              color: 'var(--ink-3)',
              borderLeft: '1px solid var(--rule)',
            }}
          >
            {INTENT_LABEL[msg.intent] || msg.intent}
          </span>
        )}
        {!isUser && msg.latencyMs !== undefined && (
          <span
            className="mono text-[10px] ml-auto"
            style={{ color: 'var(--ink-3)' }}
          >
            {msg.latencyMs}ms
          </span>
        )}
      </header>

      {/* 主体：左侧 ruler + 内容 */}
      <div className="flex gap-4">
        <div
          className="shrink-0 self-stretch"
          style={{
            width: 2,
            background: isUser ? 'var(--rule)' : 'var(--amber)',
            opacity: isUser ? 1 : 0.85,
          }}
        />
        <div className="flex-1 min-w-0">
          {/* 思考中（pending 且无 token） */}
          {!isUser && msg.status === 'pending' && msg.text === '' && (
            <div
              className="mono uppercase text-[11px] tracking-[0.18em]"
              style={{ color: 'var(--ink-3)' }}
            >
              <span className="inline-flex items-center gap-1">
                <span className="caret" style={{ height: '0.8em', background: 'var(--ink-3)' }} />
                正在思考
              </span>
            </div>
          )}

          {/* 工具调用小票流（只在 ai 且有 toolCalls 时显示） */}
          {!isUser && msg.toolCalls.length > 0 && (
            <ToolReceipts calls={msg.toolCalls} />
          )}

          {/* 正文段落 */}
          {msg.text && (
            <Stanza
              text={msg.text}
              streaming={msg.status === 'streaming'}
              role={msg.role}
            />
          )}

          {/* 错误 */}
          {msg.status === 'error' && msg.errorText && (
            <div
              className="mt-2 px-3 py-2 mono text-[12px]"
              style={{
                background: 'var(--crimson-soft)',
                color: 'var(--crimson)',
                border: '1px solid var(--crimson)',
                borderRadius: 'var(--radius-xs)',
              }}
            >
              ! {msg.errorText}
            </div>
          )}

          {/* Widget 区（按 intent 渲染，不渲染则返回 null） */}
          {!isUser && msg.status === 'done' && (
            <div className="mt-4">{renderWidget(msg)}</div>
          )}
        </div>
      </div>
    </div>
  )
}

function FastPathStamp() {
  return (
    <span
      className={cn('fastpath-stamp inline-flex items-center gap-1 px-1.5')}
      style={{
        color: 'var(--amber)',
        border: '1px solid var(--amber)',
        background: 'var(--amber-soft)',
        fontFamily: 'var(--font-mono)',
        fontSize: 10,
        letterSpacing: '0.2em',
        textTransform: 'uppercase',
        fontWeight: 700,
        borderRadius: 'var(--radius-xs)',
      }}
    >
      <Zap size={10} />
      fast
    </span>
  )
}

// ── 工具调用小票流 ──────────────────────────────────────────

function ToolReceipts({ calls }: { calls: ToolCallRecord[] }) {
  return (
    <div className="mb-3 space-y-1.5">
      {calls.map((c, i) => (
        <ToolReceipt key={i} call={c} />
      ))}
    </div>
  )
}

function ToolReceipt({ call }: { call: ToolCallRecord }) {
  const finished = call.finishedAt !== undefined
  const duration = finished && call.startedAt ? call.finishedAt! - call.startedAt : undefined
  const isError = call.success === false

  return (
    <div className="relative pl-3">
      {/* 左侧细线（动画展开） */}
      <span
        aria-hidden
        className="absolute left-0 top-1/2 ticket-rule"
        style={{
          width: 8,
          background: isError ? 'var(--crimson)' : finished ? 'var(--olive)' : 'var(--ink-3)',
        }}
      />
      <div className="flex items-center gap-3 mono text-[11px] tracking-[0.04em]">
        <span style={{ color: 'var(--ink-3)' }}>→</span>
        <span style={{ color: 'var(--ink-2)' }}>{call.tool}</span>
        <span style={{ color: 'var(--ink-3)' }}>·</span>
        <span style={{ color: 'var(--ink-3)' }}>{toolLabel(call.tool)}</span>
        {finished && duration !== undefined && (
          <>
            <span style={{ color: 'var(--ink-3)' }}>·</span>
            <span style={{ color: 'var(--ink-2)' }}>{duration}ms</span>
          </>
        )}
        <span
          className="ml-1"
          style={{
            color: isError
              ? 'var(--crimson)'
              : finished
                ? 'var(--jade)'
                : 'var(--ink-3)',
          }}
        >
          {isError ? '✗' : finished ? '✓' : '⋯'}
        </span>
      </div>
    </div>
  )
}
