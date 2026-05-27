import { safeDeeplink, type AlertItem } from '@/lib/alertsApi'

const SEVERITY_COLOR: Record<string, string> = {
  critical: 'var(--err)',
  warning: 'var(--warn)',
  info: 'var(--info)',
}

export function AlertRow({ alert }: { alert: AlertItem }) {
  const color = SEVERITY_COLOR[alert.severity] ?? 'var(--tx-3)'
  const href = safeDeeplink(alert.deeplink)
  const time = new Date(alert.triggered_at).toLocaleTimeString('zh-CN', {
    hour: '2-digit', minute: '2-digit',
  })
  const statusLabel = { sent: '已通知', pending: '通知中', failed: '通知失败' }[alert.push_status]

  return (
    <div className="event-row" data-testid="alert-row">
      <div className="event-time">{time}</div>
      <div className="event-icon" style={{ background: 'rgba(245,165,36,0.15)', color }}>!</div>
      <div className="flex-1 text-[12.5px]">
        <span style={{ color: 'var(--tx-1)' }}>{alert.title}</span>
        {' · '}
        <span style={{ color: 'var(--tx-3)' }}>{alert.body}</span>
        {' · '}
        <span className="mono" style={{ color: 'var(--tx-4)' }}>{statusLabel}</span>
        {href && (
          <>
            {' · '}
            <a href={href} style={{ color: 'var(--brand-2)' }}>查看</a>
          </>
        )}
      </div>
    </div>
  )
}
