// Which stored days show the patent idea. The days are chosen by these rules when the page is open; no date or number is written in the code.
import { getAlerts } from '../../services/alertsApi'
import { newestFirst } from '../../hooks/useAlertStream'
import type { AdaptiveReady, MarketAlert, TriggerName } from '../../types/api'

/** Bitcoin on Binance: keyless data, analysed for every visitor. */
export const DEMO = { id: 'CRYPTO:BTC-USDT', name: 'Bitcoin' }
export const demoHref = (id: string, section: string, day?: string | null) => `/intelligence?id=${id}${day ? `&day=${day}` : ''}#${section}`

const raisedBy = (alert: MarketAlert, name: TriggerName) => alert.triggers.some((t) => t.name === name)
const newest = (alerts: MarketAlert[], rule: (a: MarketAlert) => boolean) => alerts.filter((a) => !a.withdrawn && a.score !== null && rule(a)).sort(newestFirst)[0] ?? null

/** Rule A: the newest alert whose only trigger is the adaptive limit. */
export const adaptiveOnlyDay = (alerts: MarketAlert[]) => newest(alerts, (a) => a.triggers.length === 1 && raisedBy(a, 'adaptive_limit'))
/** The instruments with a day for rule A: Bitcoin first when it has one, then the instrument with the newest such day. */
export const demoInstruments = (alerts: MarketAlert[]) => {
  const ids = new Set(alerts.filter((a) => adaptiveOnlyDay([a])).sort(newestFirst).map((a) => a.instrument_id))
  return ids.delete(DEMO.id) ? [DEMO.id, ...ids] : [...ids]
}
/** Rule B: the newest alert above the fixed limit. */
export const fixedLimitDay = (alerts: MarketAlert[]) => newest(alerts, (a) => raisedBy(a, 'fixed_threshold'))

/** The stored alerts as the current result sees them. An alert of an older run can carry another limit, and its day can be out of the window or no longer flagged. */
export function asOfNow(alerts: MarketAlert[], { series, current }: AdaptiveReady): MarketAlert[] {
  const days = new Map(series.map((d) => [d.date, d]))
  return alerts.flatMap((alert) => {
    const day = days.get(alert.trading_date)
    if (!day || day.score === null || day.triggers.length === 0) return []
    const triggers = day.triggers.map((name) => {
      const old = alert.triggers.find((t) => t.name === name) ?? { name, label: name, value: null, limit: null }
      return name === 'adaptive_limit' ? { ...old, value: day.score, limit: day.limit } : name === 'fixed_threshold' ? { ...old, value: day.score, limit: current.fixed_limit } : old
    })
    return [{ ...alert, triggers }]
  })
}

export const limitOf = (alert: MarketAlert, name: TriggerName) => alert.triggers.find((t) => t.name === name)?.limit ?? null
export const getDemoAlerts = (signal?: AbortSignal) => getAlerts({ limit: 100, signal }).then((d) => d.alerts)
