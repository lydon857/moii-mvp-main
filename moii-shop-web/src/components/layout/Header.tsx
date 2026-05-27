import { useConfig } from '@/store/chat'
import { Database, Beaker, Activity } from 'lucide-react'

export function Header() {
  const { useMock, setConfig, baseUrl } = useConfig()

  return (
    <header
      className="flex items-center justify-between px-6 shrink-0"
      style={{
        height: 'var(--layout-header)',
        borderBottom: '1px solid var(--rule)',
        background: 'var(--paper)',
      }}
    >
      {/* 左侧：当前路径 / 时段 */}
      <div className="flex items-baseline gap-3">
        <span
          className="font-serif text-ink"
          style={{ fontSize: 18, fontWeight: 700, letterSpacing: '0.02em' }}
        >
          工作台
        </span>
        <span className="mono uppercase text-[10px] tracking-[0.2em] text-ink-3">
          / WORKBENCH
        </span>
      </div>

      {/* 右侧：状态指示 */}
      <div className="flex items-center gap-4">
        <StatusDot label={useMock ? '演示数据' : '已连后端'} ok={!useMock} />
        <button
          onClick={() => setConfig({ useMock: !useMock })}
          className="mono uppercase text-[10px] tracking-[0.2em] flex items-center gap-1.5 px-2.5 py-1 transition-colors hover:text-ink"
          style={{
            color: 'var(--ink-3)',
            border: '1px solid var(--rule)',
            borderRadius: 'var(--radius-xs)',
          }}
          title="切换 Mock / 真实后端"
        >
          {useMock ? <Beaker size={11} /> : <Database size={11} />}
          {useMock ? 'mock' : 'live'}
        </button>
        <code
          className="mono text-[10px] text-ink-3 hidden lg:inline"
          title="Backend Base URL"
        >
          {baseUrl || 'proxy → :8200'}
        </code>
      </div>
    </header>
  )
}

function StatusDot({ label, ok }: { label: string; ok: boolean }) {
  return (
    <span className="flex items-center gap-1.5 mono text-[11px] text-ink-2">
      <Activity size={11} style={{ color: ok ? 'var(--jade)' : 'var(--amber)' }} />
      {label}
    </span>
  )
}
