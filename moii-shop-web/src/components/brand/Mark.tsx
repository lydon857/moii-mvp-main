/**
 * 八哥几何派 Mark
 *
 * 构造：
 * - 菱形主体（鸟头）
 * - 三角形喙（向右出锋）
 * - 一个小琥珀点作为眼
 *
 * 单色绘制（fill currentColor），眼睛用 amber 强制色。
 */

interface MarkProps {
  size?: number
  className?: string
  withEye?: boolean
}

export function Mark({ size = 28, className, withEye = true }: MarkProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      role="img"
      aria-label="八哥"
    >
      {/* 菱形主体 — 鸟侧头 */}
      <path
        d="M16 4 L26 16 L16 28 L6 16 Z"
        fill="currentColor"
      />
      {/* 三角形喙 */}
      <path
        d="M26 16 L31 13 L31 19 Z"
        fill="currentColor"
      />
      {/* 眼睛 */}
      {withEye && (
        <circle cx="13" cy="14" r="1.6" fill="var(--amber)" />
      )}
    </svg>
  )
}

export function Wordmark({ size = 22, className }: { size?: number; className?: string }) {
  return (
    <span
      className={className}
      style={{
        fontFamily: 'var(--font-serif)',
        fontWeight: 900,
        fontSize: size,
        letterSpacing: '0.02em',
        display: 'inline-flex',
        alignItems: 'baseline',
        gap: '2px',
        lineHeight: 1,
      }}
    >
      八哥
      <span style={{ color: 'var(--amber)', fontSize: '0.5em', transform: 'translateY(-0.2em)' }}>·</span>
    </span>
  )
}
