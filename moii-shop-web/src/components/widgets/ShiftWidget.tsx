import type { ShiftSummaryData } from '@/types/api'
import { Panel, HeroStat, Stat, Divider, ProgressRow } from './_primitives'
import { formatDuration, splitYuan } from '@/lib/utils'

const INCOME_LABEL: Record<string, string> = {
  internet_fee_amount_yuan: '网费',
  merchandise_amount_yuan: '商品',
  quda_group_buy_amount_yuan: '去哒团购',
  douyin_tuangou_amount_yuan: '抖音团购',
  coupon_amount_yuan: '券售卖',
  seat_reservation_amount_yuan: '订座',
  zulin_amount_yuan: '租赁',
  staff_tip_amount_yuan: '员工打赏',
  other_income_amount_yuan: '其他',
}

const CHANNEL_LABEL: Record<string, string> = {
  cash_amount_yuan: '现金',
  online_amount_yuan: '在线',
  third_party_channel_amount_yuan: '三方',
  member_account_amount_yuan: '会员账户',
}

function parseYuan(s: string | undefined): number {
  if (!s) return 0
  return Number(String(s).replace(/[^0-9.-]/g, '')) || 0
}

interface Props {
  data: ShiftSummaryData
}

export function ShiftWidget({ data }: Props) {
  const shift = data.current_shifts[0]
  const totalRevenue = data.settlement_summary.current_shift_revenue_amount_yuan
  const incomeMax = Math.max(
    ...Object.values(data.income_summary).map(parseYuan),
    0.0001,
  )

  return (
    <Panel
      title="当班汇总"
      subtitle="manager.shift"
      meta={shift ? `${shift.operator} · 已 ${formatDuration(shift.shift_second_num)}` : undefined}
    >
      <div className="grid grid-cols-3 gap-4 mb-2">
        <div className="col-span-2">
          <HeroStat
            label="本班收入"
            value={totalRevenue}
            trend={`${data.shift_count} 个进行中班次`}
          />
        </div>
        <div className="flex flex-col gap-3">
          <Stat
            label="实交"
            value={data.settlement_summary.current_shift_actual_paid_amount_yuan}
          />
          <Stat
            label="留存"
            value={data.settlement_summary.current_shift_carryover_amount_yuan}
          />
          <Stat
            label="上班结转"
            value={data.settlement_summary.previous_shift_carryover_amount_yuan}
          />
        </div>
      </div>

      <Divider label="收入构成" />
      <div className="grid grid-cols-1 gap-2.5">
        {Object.entries(data.income_summary)
          .filter(([, v]) => parseYuan(v) > 0)
          .sort((a, b) => parseYuan(b[1]) - parseYuan(a[1]))
          .map(([k, v]) => {
            const { num, unit } = splitYuan(v)
            return (
              <ProgressRow
                key={k}
                label={INCOME_LABEL[k] || k}
                value={
                  <>
                    {num}
                    <span className="text-[10px] ml-0.5" style={{ color: 'var(--ink-2)' }}>
                      {unit}
                    </span>
                  </>
                }
                ratio={parseYuan(v) / incomeMax}
              />
            )
          })}
      </div>

      <Divider label="支付渠道" />
      <div className="grid grid-cols-4 gap-3">
        {Object.entries(data.channel_summary).map(([k, v]) => (
          <Stat key={k} label={CHANNEL_LABEL[k] || k} value={v} />
        ))}
      </div>
    </Panel>
  )
}
