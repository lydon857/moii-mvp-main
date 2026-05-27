import type { RechargeRankData } from '@/types/api'
import { Panel, HeroStat, Stat, Divider, DataTable } from './_primitives'

interface Props {
  data: RechargeRankData
}

export function RechargeRankWidget({ data }: Props) {
  const rows = data.rankings.map((r) => ({
    rank: <span className="mono" style={{ color: 'var(--amber)', fontWeight: 700 }}>{String(r.rank).padStart(2, '0')}</span>,
    name: (
      <div className="flex flex-col">
        <span style={{ color: 'var(--ink)' }}>{r.user_name}</span>
        <span className="mono text-[10px]" style={{ color: 'var(--ink-3)' }}>
          {r.level_name || '—'} · {r.card_no || '—'}
        </span>
      </div>
    ),
    amount: <span style={{ color: 'var(--ink)', fontWeight: 600 }}>{r.recharge_amount_yuan}</span>,
    count: `${r.recharge_count} 次`,
  }))

  return (
    <Panel
      title="充值排行"
      subtitle="manager.recharge_rank"
      meta={`top ${data.limit} · ${data.recharge_user_count} 位会员`}
    >
      <div className="grid grid-cols-3 gap-4 mb-3">
        <div className="col-span-2">
          <HeroStat
            label="累计充值"
            value={data.total_recharge_amount_yuan}
            trend={`${data.total_recharge_count} 次`}
          />
        </div>
        <div className="flex flex-col gap-3">
          <Stat label="贡献会员" value={data.recharge_user_count} hint="人" />
          <Stat label="平均次数" value={(data.total_recharge_count / Math.max(1, data.recharge_user_count)).toFixed(1)} hint="次/人" />
        </div>
      </div>

      <Divider label="榜单" />
      <DataTable
        cols={[
          { key: 'rank', label: '#', align: 'left' },
          { key: 'name', label: '会员', align: 'left' },
          { key: 'amount', label: '金额', align: 'right' },
          { key: 'count', label: '次数', align: 'right' },
        ]}
        rows={rows}
      />
    </Panel>
  )
}
