/** GET /api/alerts 客户端 —— 通道 B 只读告警 feed。 */

export interface AlertItem {
  alert_id: string
  store_id: string
  rule_type: 'device_offline' | 'revenue_drop' | 'occupancy_anomaly' | 'storm_aggregated' | string
  severity: string
  title: string
  body: string
  triggered_at: string
  push_status: 'pending' | 'sent' | 'failed'
  deeplink: string | null
}

export interface AlertsResponse {
  success: boolean
  data: AlertItem[]
  error: string | null
  meta: { count: number; limit: number; truncated: boolean }
}

export interface AlertsApiConfig {
  baseUrl: string
  token: string
  operatorId: string
}

/** 同源相对路径校验：防 open-redirect / javascript: 注入。非法返回 null。 */
export function safeDeeplink(deeplink: string | null): string | null {
  if (!deeplink) return null
  if (!deeplink.startsWith('/') || deeplink.startsWith('//')) return null
  return deeplink
}

export async function fetchAlerts(
  cfg: AlertsApiConfig,
  opts: { since?: string; limit?: number } = {},
): Promise<AlertsResponse> {
  const base = cfg.baseUrl.replace(/\/$/, '')
  const params = new URLSearchParams()
  if (opts.since) params.set('since', opts.since)
  if (opts.limit) params.set('limit', String(opts.limit))
  const qs = params.toString()
  const url = `${base}/api/alerts${qs ? `?${qs}` : ''}`
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${cfg.token}`, 'X-Operator-Id': cfg.operatorId || 'op-test' },
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return (await res.json()) as AlertsResponse
}
