import type {
  GoodsCategoriesData,
  GoodsListData,
  GoodsStockData,
} from '@/types/api'
import { Panel, Stat, Divider, DataTable, HeroStat } from './_primitives'

/** goods.categories - 网格 */
export function GoodsCategoriesWidget({ data }: { data: GoodsCategoriesData }) {
  return (
    <Panel
      title="商品分类"
      subtitle="goods.categories"
      meta={`${data.length} 类`}
    >
      <div className="grid grid-cols-3 gap-2">
        {data.map((c) => (
          <div
            key={c.id}
            className="px-3 py-2 flex items-baseline justify-between"
            style={{
              border: '1px solid var(--rule)',
              borderRadius: 'var(--radius-xs)',
              background: 'var(--paper)',
            }}
          >
            <span style={{ color: 'var(--ink)', fontSize: 13 }}>{c.name || '未命名'}</span>
            <span className="mono text-[10px]" style={{ color: 'var(--ink-3)' }}>
              #{c.id}
            </span>
          </div>
        ))}
      </div>
    </Panel>
  )
}

/** goods.list */
export function GoodsListWidget({ data }: { data: GoodsListData }) {
  const rows = data.map((g) => ({
    name: (
      <div className="flex flex-col">
        <span style={{ color: 'var(--ink)' }}>{g.goods_name}</span>
        <span className="mono text-[10px]" style={{ color: 'var(--ink-3)' }}>
          {g.category_info?.name || '—'} · #{g.id}
        </span>
      </div>
    ),
    tags: (
      <span className="flex gap-1 flex-wrap">
        {g.is_hote === 1 && <Tag color="amber">热销</Tag>}
        {g.is_recomme === 1 && <Tag color="olive">推荐</Tag>}
      </span>
    ),
    price: (
      <span style={{ color: 'var(--ink)', fontWeight: 600 }}>
        {g.sale_price || '—'}
      </span>
    ),
  }))

  return (
    <Panel
      title="商品列表"
      subtitle="goods.list"
      meta={`${data.length} 个`}
    >
      <DataTable
        cols={[
          { key: 'name', label: '商品', align: 'left' },
          { key: 'tags', label: '标签', align: 'left' },
          { key: 'price', label: '售价', align: 'right' },
        ]}
        rows={rows}
      />
    </Panel>
  )
}

/** goods.stock */
export function GoodsStockWidget({ data }: { data: GoodsStockData }) {
  const total = data.total_inventory_num
  return (
    <Panel
      title={`库存 · ${data.goods_name || `#${data.goods_id}`}`}
      subtitle="goods.stock"
      meta={`${data.warehouse_stocks.length} 仓库`}
    >
      <div className="grid grid-cols-3 gap-4">
        <div className="col-span-2">
          <HeroStat label="总库存" value={total} trend="件" />
        </div>
        <div>
          <Stat label="商品 ID" value={`#${data.goods_id}`} />
        </div>
      </div>
      <Divider label="仓库分布" />
      <div className="flex flex-col gap-2">
        {data.warehouse_stocks.map((w) => {
          const pct = total > 0 ? w.inventory_num / total : 0
          return (
            <div key={w.warehouse_id} className="flex flex-col gap-1.5">
              <div className="flex items-baseline justify-between text-[12px]">
                <span style={{ color: 'var(--ink-2)' }}>仓库 #{w.warehouse_id}</span>
                <span className="mono tabular" style={{ color: 'var(--ink)', fontWeight: 600 }}>
                  {w.inventory_num} 件 <span style={{ color: 'var(--ink-3)' }}>· {(pct * 100).toFixed(0)}%</span>
                </span>
              </div>
              <div style={{ height: 4, background: 'var(--paper-3)' }}>
                <span
                  style={{
                    display: 'block',
                    height: '100%',
                    width: `${pct * 100}%`,
                    background: 'var(--olive)',
                    transition: 'width 480ms var(--ease-out-expo)',
                  }}
                />
              </div>
            </div>
          )
        })}
      </div>
    </Panel>
  )
}

function Tag({ children, color }: { children: React.ReactNode; color: 'amber' | 'olive' }) {
  return (
    <span
      className="mono uppercase text-[9px] tracking-[0.18em] px-1.5 py-0.5"
      style={{
        color: color === 'amber' ? 'var(--amber)' : 'var(--olive)',
        border: `1px solid ${color === 'amber' ? 'var(--amber)' : 'var(--olive)'}`,
        borderRadius: 'var(--radius-xs)',
      }}
    >
      {children}
    </span>
  )
}
