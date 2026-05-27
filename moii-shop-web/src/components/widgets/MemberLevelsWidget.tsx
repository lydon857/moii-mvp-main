import type { MemberLevelsData } from '@/types/api'
import { Panel, HeroStat, Stat, Divider, ProgressRow } from './_primitives'

interface Props {
  data: MemberLevelsData
}

const RANGE_LABEL: Record<string, string> = {
  today: '今日',
  week: '本周',
  month: '本月',
  custom: '自定义',
}

export function MemberLevelsWidget({ data }: Props) {
  const total = data.total_member_count || 1
  const sorted = [...data.levels].sort((a, b) => b.account_level - a.account_level)

  return (
    <Panel
      title="会员等级分布"
      subtitle="manager.member_levels"
      meta={`${RANGE_LABEL[data.range_type] || data.range_type} · 不含 0 等级`}
    >
      <div className="grid grid-cols-3 gap-4 mb-2">
        <div className="col-span-2">
          <HeroStat label="会员总数" value={data.total_member_count} trend={`新增 ${data.new_member_count}`} />
        </div>
        <div className="flex flex-col gap-3">
          <Stat label="等级数" value={data.levels.length} hint="档" />
          <Stat
            label="最高占比"
            value={`${((Math.max(...data.levels.map((l) => l.total_member_count)) / total) * 100).toFixed(1)}`}
            hint="%"
          />
        </div>
      </div>

      <Divider label="按等级" />
      <div className="grid grid-cols-1 gap-2.5">
        {sorted.map((l) => {
          const pct = (l.total_member_count / total) * 100
          return (
            <ProgressRow
              key={l.account_level}
              label={`${l.level_name} · L${l.account_level}`}
              value={`${l.total_member_count} 人`}
              ratio={l.total_member_count / total}
              rightSlot={`${pct.toFixed(1)}% · 新增 ${l.new_member_count}`}
            />
          )
        })}
      </div>
    </Panel>
  )
}
