/**
 * Widget 基础组件 — 报刊栏目感
 * 直角形状 + 实线分割 + 等宽数字 + 排印对比
 */
import type { ReactNode } from 'react'
import { splitYuan } from '@/lib/utils'

export function Panel({
  title,
  subtitle,
  meta,
  children,
}: {
  title: ReactNode
  subtitle?: ReactNode
  meta?: ReactNode
  children: ReactNode
}) {
  return (
    <section
      style={{
        background: 'var(--paper-2)',
        border: '1px solid var(--rule)',
        borderRadius: 'var(--radius-md)',
      }}
    >
      <header
        className="flex items-end justify-between gap-3 px-4 pt-3 pb-2"
        style={{ borderBottom: '1px solid var(--rule)' }}
      >
        <div className="flex items-baseline gap-3 flex-wrap">
          <h3
            className="font-serif"
            style={{ color: 'var(--ink)', fontSize: 16, fontWeight: 700, letterSpacing: '0.02em' }}
          >
            {title}
          </h3>
          {subtitle && (
            <span
              className="mono uppercase text-[10px] tracking-[0.2em]"
              style={{ color: 'var(--ink-3)' }}
            >
              {subtitle}
            </span>
          )}
        </div>
        {meta && (
          <span
            className="mono text-[11px]"
            style={{ color: 'var(--ink-3)' }}
          >
            {meta}
          </span>
        )}
      </header>
      <div className="p-4">{children}</div>
    </section>
  )
}

/**
 * 大数指标：宋体阿拉伯数字（视觉份量），右下小单位
 */
export function HeroStat({
  label,
  value,
  trend,
}: {
  label: string
  value: string | number | null | undefined
  trend?: ReactNode
}) {
  const { num, unit } = splitYuan(value as string | number | null | undefined)
  return (
    <div className="flex flex-col gap-1.5">
      <span
        className="mono uppercase text-[10px] tracking-[0.22em]"
        style={{ color: 'var(--ink-3)' }}
      >
        {label}
      </span>
      <div className="flex items-baseline gap-2">
        <span
          className="tabular"
          style={{
            fontFamily: 'var(--font-serif)',
            fontWeight: 900,
            fontSize: 'var(--text-hero)',
            lineHeight: 1.05,
            color: 'var(--ink)',
            letterSpacing: '-0.02em',
          }}
        >
          {num}
        </span>
        {unit && (
          <span
            className="font-serif"
            style={{ color: 'var(--ink-2)', fontSize: 18, fontWeight: 500 }}
          >
            {unit}
          </span>
        )}
        {trend && (
          <span className="mono text-[11px] ml-2" style={{ color: 'var(--ink-3)' }}>
            {trend}
          </span>
        )}
      </div>
    </div>
  )
}

/**
 * 中等指标：等宽数字
 */
export function Stat({
  label,
  value,
  hint,
}: {
  label: string
  value: string | number | null | undefined
  hint?: ReactNode
}) {
  const { num, unit } = splitYuan(value as string | number | null | undefined)
  return (
    <div className="flex flex-col gap-1">
      <span
        className="mono uppercase text-[10px] tracking-[0.18em]"
        style={{ color: 'var(--ink-3)' }}
      >
        {label}
      </span>
      <div className="flex items-baseline gap-1">
        <span
          className="tabular"
          style={{
            fontFamily: 'var(--font-mono)',
            fontWeight: 700,
            fontSize: 18,
            color: 'var(--ink)',
          }}
        >
          {num}
        </span>
        {unit && (
          <span
            className="text-[11px]"
            style={{ color: 'var(--ink-2)', marginLeft: 1 }}
          >
            {unit}
          </span>
        )}
      </div>
      {hint && (
        <span className="mono text-[10px]" style={{ color: 'var(--ink-3)' }}>
          {hint}
        </span>
      )}
    </div>
  )
}

/**
 * 横向比例条（带数据 + 占比）
 */
export function ProgressRow({
  label,
  value,
  ratio,
  rightSlot,
}: {
  label: string
  value: ReactNode
  ratio: number      // 0~1
  rightSlot?: ReactNode
}) {
  const pct = Math.max(0, Math.min(1, ratio))
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-2 text-[12px]">
        <span style={{ color: 'var(--ink-2)' }}>{label}</span>
        <span className="mono tabular" style={{ color: 'var(--ink)', fontWeight: 600 }}>
          {value}
          {rightSlot && (
            <span className="ml-2 text-[10px]" style={{ color: 'var(--ink-3)' }}>
              {rightSlot}
            </span>
          )}
        </span>
      </div>
      <div
        className="relative"
        style={{
          height: 4,
          background: 'var(--paper-3)',
          borderRadius: 1,
        }}
      >
        <span
          aria-hidden
          className="absolute left-0 top-0 h-full"
          style={{
            width: `${pct * 100}%`,
            background: 'var(--amber)',
            transition: 'width 480ms var(--ease-out-expo)',
          }}
        />
      </div>
    </div>
  )
}

/**
 * 横向分隔
 */
export function Divider({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 my-3">
      {label && (
        <span
          className="mono uppercase text-[10px] tracking-[0.22em]"
          style={{ color: 'var(--ink-3)' }}
        >
          {label}
        </span>
      )}
      <span
        className="flex-1"
        style={{ height: 1, background: 'var(--rule)' }}
      />
    </div>
  )
}

/**
 * 数据表头 / 行
 */
export function DataTable({
  cols,
  rows,
}: {
  cols: Array<{ key: string; label: string; align?: 'left' | 'right' }>
  rows: Array<Record<string, ReactNode>>
}) {
  return (
    <table className="w-full" style={{ borderCollapse: 'collapse' }}>
      <thead>
        <tr style={{ borderBottom: '1px solid var(--rule)' }}>
          {cols.map((c) => (
            <th
              key={c.key}
              className="mono uppercase text-[10px] tracking-[0.2em] py-2 px-1"
              style={{
                color: 'var(--ink-3)',
                textAlign: c.align ?? 'left',
                fontWeight: 500,
              }}
            >
              {c.label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr
            key={i}
            style={{ borderBottom: '1px dashed var(--rule)' }}
          >
            {cols.map((c) => (
              <td
                key={c.key}
                className="py-2 px-1 text-[12.5px]"
                style={{
                  color: 'var(--ink)',
                  textAlign: c.align ?? 'left',
                  fontFamily:
                    c.align === 'right' ? 'var(--font-mono)' : 'inherit',
                }}
              >
                {r[c.key]}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
