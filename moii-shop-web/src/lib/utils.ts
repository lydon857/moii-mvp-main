/**
 * 通用工具函数
 */

/**
 * 类名拼接（无依赖小实现 — 不引入 clsx 占体积）
 */
export function cn(...args: Array<string | false | null | undefined>): string {
  return args.filter(Boolean).join(' ')
}

/**
 * 把"X.XX元"或纯数字转成显示用 { num: '12,345.67', unit: '元' }
 */
export function splitYuan(s: string | number | null | undefined): { num: string; unit: string } {
  if (s === null || s === undefined) return { num: '—', unit: '' }
  const str = String(s).trim()
  const m = str.match(/^(-?[0-9.,]+)(.*)$/)
  if (!m) return { num: str, unit: '' }
  const raw = m[1].replace(/,/g, '')
  const n = Number(raw)
  if (!Number.isFinite(n)) return { num: m[1], unit: m[2].trim() }
  return {
    num: n.toLocaleString('zh-CN', { minimumFractionDigits: n % 1 === 0 ? 0 : 2, maximumFractionDigits: 2 }),
    unit: m[2].trim() || '元',
  }
}

/**
 * 把秒数格式化成"X小时Y分"
 */
export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return '—'
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  if (h === 0) return `${m}分`
  return `${h}时${m}分`
}

/**
 * 简短时间戳（HH:mm）
 */
export function formatHHmm(d: Date = new Date()): string {
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  return `${hh}:${mm}`
}

/**
 * 生成短 id
 */
export function shortId(prefix = 'm'): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`
}

/**
 * 安全数字（用于百分比 / 进度条）
 */
export function safeNum(v: unknown, fallback = 0): number {
  if (typeof v === 'number' && Number.isFinite(v)) return v
  if (typeof v === 'string') {
    const n = Number(v)
    if (Number.isFinite(n)) return n
  }
  return fallback
}
