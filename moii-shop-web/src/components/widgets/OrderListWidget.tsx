import type { OrderListData } from '@/types/api'
import { ORDER_STATUS_TEXT } from '@/types/api'
import { Panel, Stat, Divider } from './_primitives'

interface Props {
  data: OrderListData
}

const STATUS_COLOR: Record<number, string> = {
  1: 'var(--amber)',     // 未完成
  2: 'var(--jade)',      // 已完成
  3: 'var(--slate)',     // 已取消（兼容）
}

export function OrderListWidget({ data }: Props) {
  const total = data.length
  const finished = data.filter((o) => o.order_status === 2).length
  const pending = data.filter((o) => o.order_status === 1).length

  const sumYuan = data.reduce((acc, o) => {
    const n = Number(String(o.total_price).replace(/[^0-9.-]/g, '')) || 0
    return acc + n
  }, 0)

  return (
    <Panel
      title="最近订单"
      subtitle="order.list"
      meta={`${total} 单 · ¥${sumYuan.toFixed(2)}`}
    >
      <div className="grid grid-cols-3 gap-4 mb-3">
        <Stat label="已完成" value={finished} hint={`${total ? ((finished / total) * 100).toFixed(0) : 0}%`} />
        <Stat label="未完成" value={pending} hint={`${total ? ((pending / total) * 100).toFixed(0) : 0}%`} />
        <Stat
          label="客单价"
          value={`${total ? (sumYuan / total).toFixed(2) : '0'}`}
          hint="元"
        />
      </div>

      <Divider />

      <ul className="flex flex-col">
        {data.map((o) => (
          <li
            key={o.order_code}
            className="flex items-baseline gap-3 py-2.5"
            style={{ borderTop: '1px dashed var(--rule)' }}
          >
            <span
              aria-hidden
              style={{
                width: 8,
                height: 8,
                background: STATUS_COLOR[o.order_status] || 'var(--ink-3)',
                borderRadius: '50%',
                marginTop: 4,
              }}
            />
            <div className="flex-1 min-w-0">
              <div className="flex items-baseline gap-2">
                <span
                  className="mono text-[12px]"
                  style={{ color: 'var(--ink)' }}
                >
                  {o.order_code}
                </span>
                <span
                  className="mono uppercase text-[9px] tracking-[0.18em] px-1 py-0.5"
                  style={{
                    color: STATUS_COLOR[o.order_status] || 'var(--ink-3)',
                    border: `1px solid ${STATUS_COLOR[o.order_status] || 'var(--rule)'}`,
                    borderRadius: 'var(--radius-xs)',
                  }}
                >
                  {ORDER_STATUS_TEXT[o.order_status] || `状态 ${o.order_status}`}
                </span>
              </div>
              <div className="flex flex-wrap gap-x-3 mt-1 text-[11px]" style={{ color: 'var(--ink-3)' }}>
                <span>{o.user_name || '匿名'}</span>
                {o.pay_time && <span className="mono">{o.pay_time.slice(5, 16)}</span>}
                <span>
                  {o.goods.length > 0 && `${o.goods.length} 件商品`}
                  {o.packages.length > 0 && (o.goods.length > 0 ? ` · ${o.packages.length} 个套餐` : `${o.packages.length} 个套餐`)}
                </span>
              </div>
            </div>
            <span
              className="mono tabular shrink-0"
              style={{ color: 'var(--ink)', fontWeight: 600, fontSize: 14 }}
            >
              {o.total_price}
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  )
}
