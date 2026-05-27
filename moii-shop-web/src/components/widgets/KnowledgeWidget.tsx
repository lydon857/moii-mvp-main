import type { KnowledgeData } from '@/types/api'
import { Panel } from './_primitives'

interface Props {
  data: KnowledgeData
}

export function KnowledgeWidget({ data }: Props) {
  if (!data.chunks || data.chunks.length === 0) {
    return (
      <Panel title="知识引用" subtitle="knowledge.retrieve" meta="无结果">
        <p className="text-[13px]" style={{ color: 'var(--ink-3)' }}>
          未在知识库中找到相关条目。
        </p>
      </Panel>
    )
  }

  return (
    <Panel
      title="知识引用"
      subtitle="knowledge.retrieve"
      meta={`${data.chunks.length} 条`}
    >
      <ol className="flex flex-col">
        {data.chunks.map((c, i) => (
          <li
            key={i}
            className="flex gap-3 py-3"
            style={{
              borderTop: i === 0 ? 'none' : '1px dashed var(--rule)',
            }}
          >
            <span
              className="mono shrink-0"
              style={{
                color: 'var(--amber)',
                fontWeight: 700,
                fontSize: 12,
                marginTop: 2,
                width: 22,
              }}
            >
              [{String(i + 1).padStart(2, '0')}]
            </span>
            <div className="flex-1 min-w-0">
              <p
                className="text-[13px] leading-relaxed"
                style={{ color: 'var(--ink)' }}
              >
                {c.content}
              </p>
              <div className="mt-1.5 flex items-center gap-3 text-[10px] mono" style={{ color: 'var(--ink-3)' }}>
                {c.source && <span>{c.source}</span>}
                {c.score !== undefined && (
                  <span>
                    score <span style={{ color: 'var(--olive)' }}>{c.score.toFixed(2)}</span>
                  </span>
                )}
              </div>
            </div>
          </li>
        ))}
      </ol>
    </Panel>
  )
}
