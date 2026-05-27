import type { RevenueStatsData } from '@/types/api'
import { Panel, HeroStat, Stat, Divider, ProgressRow } from './_primitives'
import { splitYuan } from '@/lib/utils'

const RANGE_LABEL: Record<string, string> = {
  today: '今日',
  week: '本周',
  month: '本月',
  custom: '自定义',
}

function parseYuan(s: string | undefined): number {
  if (!s) return 0
  return Number(String(s).replace(/[^0-9.-]/g, '')) || 0
}

interface Props {
  data: RevenueStatsData
}

export function RevenueWidget({ data }: Props) {
  const totalSales = parseYuan(data.sales_amount_yuan)
  const max = Math.max(
    ...data.sales_by_type.map((t) => t.amount),
    1,
  )

  return (
    <Panel
      title={`${RANGE_LABEL[data.range_type] || data.range_type}营收`}
      subtitle="manager.revenue"
      meta={`${data.start_datetime?.slice(5, 16)} → ${data.end_datetime?.slice(5, 16)}`}
    >
      <div className="grid grid-cols-3 gap-4 mb-2">
        <div className="col-span-2">
          <HeroStat
            label="收入总额"
            value={data.sales_amount_yuan}
            trend={`${data.sales_count} 笔`}
          />
        </div>
        <div className="flex flex-col gap-3">
          <Stat
            label="支出"
            value={data.expend_amount_yuan}
            hint={`${data.expend_count} 笔`}
          />
          <Stat
            label="净营收"
            value={data.net_revenue_yuan}
            hint={
              totalSales > 0
                ? `${((parseYuan(data.net_revenue_yuan) / totalSales) * 100).toFixed(1)}%`
                : undefined
            }
          />
          <Stat
            label="业务类型"
            value={`${data.business_type_count}`}
            hint="种"
          />
        </div>
      </div>

      <Divider label="按业务类型" />
      <div className="grid grid-cols-1 gap-2.5">
        {data.sales_by_type
          .slice()
          .sort((a, b) => b.amount - a.amount)
          .map((t) => {
            const yuan = t.amount_yuan ?? `${(t.amount / 100).toFixed(2)}元`
            const { num, unit } = splitYuan(yuan)
            return (
              <ProgressRow
                key={t.business_type_id}
                label={t.business_type_name}
                value={
                  <>
                    {num}
                    <span className="text-[10px] ml-0.5" style={{ color: 'var(--ink-2)' }}>
                      {unit}
                    </span>
                  </>
                }
                ratio={t.amount / max}
                rightSlot={`${t.transaction_count} 单`}
              />
            )
          })}
      </div>
    </Panel>
  )
}
