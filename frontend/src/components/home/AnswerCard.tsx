import { ArrowRight } from 'lucide-react'
import { useApiResource } from '../../hooks/useApiResource'
import { getAlerts } from '../../services/alertsApi'
import type { MarketAlert, TriggerName } from '../../types/api'
import { fmtDate } from '../../utils/format'
import { alertDayHref } from '../adaptive/AlertCard'
import { Button } from '../common/Button'

// The strongest reason first: an alert can carry several triggers.
const REASONS: Array<[TriggerName, string]> = [
  ['fixed_threshold', 'The day scored above the fixed limit.'],
  ['adaptive_limit', 'The day scored above the asset’s own limit.'],
  ['deviation_consensus', 'Several measures of unusualness agreed.'],
  ['escalation', 'Unusual behaviour built up over several days.'],
]
export const EXAMPLE_HREF = '/intelligence?id=CRYPTO:BTC-USDT'

/** The most recent trading day among the stored alerts that still stand. */
export const newestAlert = (alerts: MarketAlert[]) => alerts.filter((a) => !a.withdrawn)
  .sort((a, b) => b.trading_date.localeCompare(a.trading_date) || b.first_seen_at.localeCompare(a.first_seen_at))[0]

// One real answer on the first screen. Nothing is shown that the API did not return.
export function AnswerCard() {
  // The list is not ordered by trading day, so the largest page is read to find the newest one.
  const { state } = useApiResource((signal) => getAlerts({ limit: 100, signal }), [])
  const alert = state.status === 'success' ? newestAlert(state.data.alerts) : undefined
  const example = <div className="answer-foot"><Button href={EXAMPLE_HREF} variant="secondary">Analyse Bitcoin <ArrowRight size={15} aria-hidden="true" /></Button></div>
  return <aside className="answer-card" aria-label="Newest stored alert" aria-busy={state.status === 'loading'}>
    <p className="eyebrow">NEWEST STORED ALERT</p>
    {state.status === 'loading' && <><p className="sr-only" role="status">Loading the newest alert…</p><div className="answer-skeleton" aria-hidden="true"><i /><i /><i /><i /><i /></div></>}
    {state.status === 'error' && <><h2>The newest alert could not be loaded.</h2><p className="answer-text">Nothing is shown in its place. You can still analyse an asset.</p>{example}</>}
    {state.status === 'success' && !alert && <><h2>No unusual day is stored yet.</h2><p className="answer-text">An alert appears here after an analysis finds one.</p>{example}</>}
    {alert && <>
      <p className="answer-asset"><strong>{alert.name}</strong><time dateTime={alert.trading_date}>{fmtDate(alert.trading_date)}</time></p>
      <h2>{REASONS.find(([name]) => alert.triggers.some((t) => t.name === name))?.[1] ?? 'This day raised an alert.'}</h2>
      <p className="answer-text">{alert.narrative}</p>
      <div className="answer-foot"><Button href={alertDayHref(alert)}>See why <ArrowRight size={15} aria-hidden="true" /></Button></div>
      <p className="answer-note">Daily data. This alert is an additional signal that is not validated. Not financial advice.</p>
    </>}
  </aside>
}
