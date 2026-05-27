import { useAlertsPolling } from '@/lib/useAlertsPolling'
import { AlertRow } from './AlertRow'
import type { AlertsApiConfig } from '@/lib/alertsApi'

export function AlertFeed({ cfg, enabled = true }: { cfg: AlertsApiConfig; enabled?: boolean }) {
  const { alerts, error } = useAlertsPolling(cfg, enabled)

  return (
    <div className="card p-5" data-testid="alert-feed">
      <div className="flex items-center justify-between mb-3">
        <div>
          <div className="panel-title flex items-center gap-2">
            告警<span className="live-dot" />
          </div>
          <div className="panel-sub mt-0.5">
            最近告警 · 共 {alerts.length} 条{error ? ' · 刷新失败' : ''}
          </div>
        </div>
        <div className="flex gap-1.5">
          <button className="chip brand">告警</button>
          <button className="chip" disabled>上下机</button>
          <button className="chip" disabled>AI 处理</button>
          <button className="chip" disabled>工单</button>
        </div>
      </div>
      <div className="space-y-0.5">
        {alerts.length === 0 && (
          <div className="panel-sub" data-testid="alert-empty">暂无告警</div>
        )}
        {alerts.map((a) => <AlertRow key={a.alert_id} alert={a} />)}
      </div>
    </div>
  )
}
