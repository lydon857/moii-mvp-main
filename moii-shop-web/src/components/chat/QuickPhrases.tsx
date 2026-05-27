import { useState } from 'react'
import { cn } from '@/lib/utils'

interface QuickGroup {
  key: string
  label: string
  items: string[]
}

const GROUPS: QuickGroup[] = [
  { key: 'shift', label: '当班', items: ['当班汇总', '这班营业怎么样', '本班次新增会员'] },
  { key: 'revenue', label: '营收', items: ['今天营业额多少', '本周营收对比', '本月收入', '实时概况'] },
  { key: 'member', label: '会员', items: ['有多少会员', '充值排名', '会员等级分布'] },
  { key: 'order', label: '订单', items: ['最近订单', '未付款订单', '今日订单概况'] },
  { key: 'goods', label: '商品库存', items: ['商品分类有哪些', '可乐还有多少库存', '热销商品列表'] },
  { key: 'insight', label: '经营洞察', items: ['本周经营亮点', '哪个时段营收最高', '环比上周表现'] },
  { key: 'kb', label: '知识库', items: ['会员怎么续费', '退款政策是什么', '夜场怎么计价'] },
]

interface QuickPhrasesProps {
  disabled?: boolean
  onPick: (text: string) => void
}

export function QuickPhrases({ disabled, onPick }: QuickPhrasesProps) {
  const [activeKey, setActiveKey] = useState<string>(GROUPS[0].key)
  const group = GROUPS.find((g) => g.key === activeKey) ?? GROUPS[0]

  return (
    <div
      className="px-6 pt-3 pb-1 shrink-0"
      style={{ background: 'var(--paper)', borderTop: '1px solid var(--rule)' }}
    >
      <div className="max-w-[var(--layout-content-w)] mx-auto">
        {/* 分组栏 */}
        <div className="flex items-center gap-4 mb-3 overflow-x-auto">
          <span className="mono uppercase text-[10px] tracking-[0.2em] text-ink-3 shrink-0">
            常用 ·
          </span>
          {GROUPS.map((g) => {
            const active = g.key === activeKey
            return (
              <button
                key={g.key}
                onClick={() => setActiveKey(g.key)}
                className={cn('shrink-0 transition-colors pb-1.5')}
                style={{
                  fontFamily: 'var(--font-serif)',
                  fontSize: 14,
                  fontWeight: active ? 700 : 500,
                  color: active ? 'var(--ink)' : 'var(--ink-3)',
                  borderBottom: active ? '1px solid var(--amber)' : '1px solid transparent',
                }}
              >
                {g.label}
              </button>
            )
          })}
        </div>

        {/* 短语 */}
        <div className="flex flex-wrap gap-1.5 pb-2">
          {group.items.map((q) => (
            <button
              key={q}
              disabled={disabled}
              onClick={() => onPick(q)}
              className={cn(
                'transition-colors text-[12.5px]',
                disabled && 'opacity-50 cursor-not-allowed',
              )}
              style={{
                padding: '4px 10px',
                background: 'var(--paper-2)',
                color: 'var(--ink-2)',
                border: '1px solid var(--rule)',
                borderRadius: 'var(--radius-xs)',
              }}
              onMouseEnter={(e) => {
                if (disabled) return
                e.currentTarget.style.color = 'var(--ink)'
                e.currentTarget.style.borderColor = 'var(--amber)'
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.color = 'var(--ink-2)'
                e.currentTarget.style.borderColor = 'var(--rule)'
              }}
            >
              {q}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
