import type { ChatMessage } from '@/store/chat'

interface StanzaProps {
  text: string
  streaming?: boolean
  role: ChatMessage['role']
}

/**
 * 文档式段落 — 不是气泡，是段落。
 * - 无背景，无圆角
 * - 中文 1.7 行高 + 字间疏排
 * - streaming 时尾部带琥珀光标
 */
export function Stanza({ text, streaming, role }: StanzaProps) {
  return (
    <div
      style={{
        fontFamily: 'var(--font-sans)',
        fontSize: 'var(--text-body)',
        lineHeight: 1.75,
        letterSpacing: '0.01em',
        color: role === 'user' ? 'var(--ink-2)' : 'var(--ink)',
        whiteSpace: 'pre-wrap',
        wordBreak: 'break-word',
      }}
    >
      {text}
      {streaming && <span className="caret" />}
    </div>
  )
}
