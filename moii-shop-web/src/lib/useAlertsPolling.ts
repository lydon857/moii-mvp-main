import { useEffect, useRef, useState } from 'react'
import { fetchAlerts, type AlertItem, type AlertsApiConfig } from '@/lib/alertsApi'

const POLL_INTERVAL_MS = 30_000
const MAX_BACKOFF_RETRIES = 3
const MAX_FEED_SIZE = 200

export function useAlertsPolling(cfg: AlertsApiConfig, enabled: boolean) {
  const [alerts, setAlerts] = useState<AlertItem[]>([])
  const [error, setError] = useState<string | null>(null)
  const sinceRef = useRef<string | undefined>(undefined)
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    let failures = 0

    const tick = async () => {
      try {
        const resp = await fetchAlerts(cfg, { since: sinceRef.current, limit: 50 })
        if (cancelled) return
        failures = 0
        setError(null)
        if (resp.data.length > 0) {
          setAlerts((prev) => mergeDedup(resp.data, prev))
          // 减 5s buffer 防时钟漂移漏行；data[0] 已按 triggered_at DESC
          const newest = new Date(resp.data[0].triggered_at)
          newest.setSeconds(newest.getSeconds() - 5)
          sinceRef.current = newest.toISOString()
        }
      } catch (e) {
        if (cancelled) return
        failures += 1
        setError(e instanceof Error ? e.message : String(e))
      }
      const delay = failures > 0
        ? POLL_INTERVAL_MS * Math.min(2 ** failures, 2 ** MAX_BACKOFF_RETRIES)
        : POLL_INTERVAL_MS
      timerRef.current = setTimeout(tick, delay)
    }

    const onVisible = () => {
      if (document.visibilityState === 'visible' && !cancelled) {
        if (timerRef.current) clearTimeout(timerRef.current)
        void tick()
      } else if (timerRef.current) {
        clearTimeout(timerRef.current)
      }
    }

    void tick()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      cancelled = true
      if (timerRef.current) clearTimeout(timerRef.current)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [cfg.baseUrl, cfg.token, cfg.operatorId, enabled])

  return { alerts, error }
}

function mergeDedup(incoming: AlertItem[], prev: AlertItem[]): AlertItem[] {
  const seen = new Set(prev.map((a) => a.alert_id))
  const fresh = incoming.filter((a) => !seen.has(a.alert_id))
  return [...fresh, ...prev].sort((a, b) => b.triggered_at.localeCompare(a.triggered_at)).slice(0, MAX_FEED_SIZE)
}
