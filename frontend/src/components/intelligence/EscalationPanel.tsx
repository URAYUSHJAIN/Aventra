import type { Assessment, Intelligence } from '../../types/api'
import { fmtDate, fmtScore } from '../../utils/format'
import { DayLabel } from '../adaptive/common'
import { Badge, type Tone } from '../common/Badge'
import { Panel } from '../common/Panel'
import { LineChart } from './LineChart'

const STAGE: Record<string, { text: string; tone: Tone }> = { quiet: { text: 'No build-up', tone: 'positive' }, building: { text: 'Building up', tone: 'warning' }, alert: { text: 'Build-up alert', tone: 'negative' }, insufficient_history: { text: 'Insufficient history', tone: 'neutral' } }

// Temporal escalation (ml/temporal/escalation.py): moderate deviations accumulated over several sessions, with the driving signal and the
// estimated start. It has its own alert limit and never changes the anomaly or risk score. Results stored before it existed have no `escalation`.
export function EscalationPanel({ data, focus, date = focus?.trading_date ?? data.current_assessment.trading_date, id }: { data: Intelligence; focus: Assessment | null; date?: string; id?: string }) {
  const escalation = data.escalation
  const view = focus?.escalation ?? null
  const stage = STAGE[view?.stage ?? 'insufficient_history'] ?? STAGE.insufficient_history
  return <Panel id={id} className="panel-escalation" eyebrow="TEMPORAL ESCALATION" titleId="escalation-title" title={<>Build-up over several sessions · <DayLabel date={date} /></>}
    aside={escalation?.status === 'ok' && view ? <><Badge tone={stage.tone}>{stage.text}</Badge><small className="panel-aside-note">level {fmtScore(view.level)}</small></> : undefined}>
    {!escalation ? <p className="empty-note">Escalation is unavailable: this stored result was computed before the escalation channel existed. Re-run the analysis to add it.</p>
      : escalation.status !== 'ok' ? <p className="empty-note">Escalation is unavailable: not enough history{escalation.reason ? ` (${escalation.reason})` : ''}.</p> : <>
        {view ? <p className="escalation-lead">{view.explanation}</p> : !focus && <p className="empty-note">The build-up description was not stored for this day; the chart shows its level.</p>}
        <LineChart ariaLabel={`${data.symbol} escalation level over the scoring window; ${escalation.alerts.length} alert period${escalation.alerts.length === 1 ? '' : 's'}`} height={160} focusLabel={date} highlightText="at or above the alert limit"
          points={escalation.series.map((p) => ({ label: p.date, value: p.level, highlight: (p.level ?? 0) >= 1 }))} />
        <h3>Alert periods in the scoring window ({escalation.alerts.length})</h3>
        {escalation.alerts.length === 0 ? <p className="empty-note">The level did not reach its alert limit in this window.</p>
          : <ul className="feature-list">{escalation.alerts.map((a) => <li key={a.date}><strong>{fmtDate(a.date)}{a.until !== a.date ? ` – ${fmtDate(a.until)}` : ''}</strong> {a.driver_label}, building up since {fmtDate(a.started)} (level {fmtScore(a.level)} on the first alert day)</li>)}</ul>}
        <p className="note">Moderate deviations are added up with a short memory; the alert limit (1.00) comes only from sessions before the scoring window. This level is not part of the anomaly or risk score, and it is not a forecast.</p>
      </>}
  </Panel>
}
