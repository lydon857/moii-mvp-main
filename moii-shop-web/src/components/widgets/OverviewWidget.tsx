import type { StoreOverviewData } from '@/types/api'
import { Panel, HeroStat, Stat, Divider, ProgressRow } from './_primitives'

interface Props {
  data: StoreOverviewData
}

export function OverviewWidget({ data }: Props) {
  const sortedAreas = [...data.areas].sort(
    (a, b) => b.seat_occupancy_rate_percent - a.seat_occupancy_rate_percent,
  )

  return (
    <Panel
      title="实时门店概览"
      subtitle="manager.overview"
      meta={data.last_create_datetime ? `更新于 ${data.last_create_datetime.slice(11, 16)}` : undefined}
    >
      <div className="grid grid-cols-3 gap-4 mb-2">
        <div className="col-span-2">
          <HeroStat
            label="上座率"
            value={`${data.seat_occupancy_rate_percent.toFixed(1)}%`}
            trend={`${data.online_users} 人在线 · ${data.empty_seats} 空位`}
          />
        </div>
        <div className="flex flex-col gap-3">
          <Stat label="在线终端" value={data.online_clients} hint={`/ ${data.total_clients}`} />
          <Stat label="终端在线率" value={`${data.terminal_online_rate_percent.toFixed(1)}%`} />
          <Stat label="新增上机" value={data.upclient_num} hint="人次" />
        </div>
      </div>

      <Divider label={`区域分布 · ${data.area_count} 区`} />
      <div className="grid grid-cols-1 gap-2.5">
        {sortedAreas.map((a) => (
          <ProgressRow
            key={a.area_id}
            label={a.area_name}
            value={`${a.seat_occupancy_rate_percent.toFixed(1)}%`}
            ratio={a.seat_occupancy_rate_percent / 100}
            rightSlot={`${a.online_users}/${a.total_clients} 人 · 空 ${a.empty_seats}`}
          />
        ))}
      </div>
    </Panel>
  )
}
