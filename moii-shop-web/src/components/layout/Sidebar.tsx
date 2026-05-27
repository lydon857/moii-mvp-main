import { Mark, Wordmark } from '@/components/brand/Mark'
import { cn } from '@/lib/utils'

interface NavItem {
  key: string
  label: string
  active?: boolean
  disabled?: boolean
  comingSoon?: boolean
}

const NAV: NavItem[] = [
  { key: 'workbench', label: '工作台', active: true },
  { key: 'board', label: '经营看板', disabled: true, comingSoon: true },
  { key: 'config', label: '基础配置', disabled: true, comingSoon: true },
]

const EXPLORE: NavItem[] = [
  { key: 'schedule', label: '智能排班', comingSoon: true },
  { key: 'marketing', label: '营销中心', comingSoon: true },
  { key: 'skill', label: '技能库', comingSoon: true },
]

export function Sidebar() {
  return (
    <aside
      className="hidden md:flex flex-col h-full text-ink-2 shrink-0 border-r border-rule"
      style={{ width: 'var(--layout-sidebar)', background: 'var(--paper)' }}
    >
      {/* 品牌区 */}
      <div
        className="flex items-center gap-3 px-5"
        style={{ height: 'var(--layout-header)', borderBottom: '1px solid var(--rule)' }}
      >
        <Mark size={24} className="text-ink" />
        <Wordmark size={20} className="text-ink" />
      </div>

      {/* 主导航 */}
      <nav className="flex-1 px-3 py-5 flex flex-col gap-1 overflow-y-auto">
        <SectionTitle>主面板</SectionTitle>
        {NAV.map((item) => (
          <NavRow key={item.key} item={item} />
        ))}

        <div className="h-4" />

        <SectionTitle>探索技能</SectionTitle>
        {EXPLORE.map((item) => (
          <NavRow key={item.key} item={item} />
        ))}
      </nav>

      {/* 用户区 */}
      <footer
        className="px-5 py-4 flex items-center gap-3"
        style={{ borderTop: '1px solid var(--rule)' }}
      >
        <div
          className="flex items-center justify-center font-serif font-black"
          style={{
            width: 32,
            height: 32,
            background: 'var(--paper-3)',
            color: 'var(--amber)',
            borderRadius: 'var(--radius-xs)',
            fontSize: 14,
            border: '1px solid var(--rule)',
          }}
        >
          店
        </div>
        <div className="flex flex-col leading-tight">
          <span className="text-ink text-sm font-medium">店长</span>
          <span className="mono text-ink-3 text-[11px]">朝阳一店 · 5009992233</span>
        </div>
      </footer>
    </aside>
  )
}

function SectionTitle({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="mono uppercase tracking-[0.18em] text-ink-3 mb-2 mt-1 px-2"
      style={{ fontSize: 10 }}
    >
      {children}
    </div>
  )
}

function NavRow({ item }: { item: NavItem }) {
  const { label, active, disabled, comingSoon } = item
  return (
    <button
      disabled={disabled}
      className={cn(
        'flex items-center gap-3 px-2.5 py-2 text-left transition-colors',
        'border-l-2',
        active
          ? 'border-l-amber text-ink'
          : 'border-l-transparent text-ink-2 hover:text-ink hover:bg-paper-2',
        (disabled || comingSoon) && 'opacity-50 cursor-not-allowed hover:bg-transparent',
      )}
      style={{
        borderLeftColor: active ? 'var(--amber)' : 'transparent',
        background: active ? 'var(--paper-2)' : 'transparent',
      }}
    >
      <span
        className="font-serif"
        style={{ fontSize: 15, fontWeight: active ? 700 : 500 }}
      >
        {label}
      </span>
      {comingSoon && (
        <span
          className="ml-auto mono text-[9px] uppercase tracking-wider px-1.5 py-0.5"
          style={{
            background: 'var(--paper-3)',
            color: 'var(--ink-3)',
            borderRadius: 'var(--radius-xs)',
          }}
        >
          soon
        </span>
      )}
    </button>
  )
}
