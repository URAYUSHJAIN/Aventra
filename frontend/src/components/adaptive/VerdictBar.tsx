import type { ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, CircleHelp, TrendingUp, Waves, type LucideIcon } from 'lucide-react'
import type { FigureKey, ResultChanges } from '../../hooks/useResultChanges'
import type { Assessment, Intelligence, MarketAlert } from '../../types/api'
import { fmtCompact, fmtPctAbs, fmtRiskScore, fmtScore } from '../../utils/format'
import { readable, verdictWords, type DayState } from '../../utils/verdict'
import { fingerprintTone, riskTone, severityTone } from '../common/Badge'
import { Metric } from '../common/Metric'
import { DayLabel, STATE_TEXT } from './common'

const ICON: Record<DayState, LucideIcon> = { calm_usual: CheckCircle2, calm_unusual: AlertTriangle, turbulent_usual: Waves, turbulent_unusual: AlertTriangle, flagged_fixed_only: AlertTriangle, escalation_alert: TrendingUp, not_scored: CircleHelp, below_fixed_only: CircleHelp }
const LEVEL_TEXT: Record<string, string> = { normal: 'Normal', mild_deviation: 'Mild deviation', elevated_deviation: 'Elevated', high_deviation: 'High deviation', insufficient_history: 'Insufficient history' }

/** A figure that differs from the previous run: tinted once, with the old value beside it. */
export function Changed({ name, changes, children }: { name: FigureKey; changes?: ResultChanges | null; children: ReactNode }) {
  const was = changes?.was[name]
  return was === undefined ? <>{children}</> : <span className="value-changed" key={changes!.runId}>{children} <small className="was">was {was}</small></span>
}

/** What the evaluation of the limit found. Results stored before it still carry the provisional settings. */
function noticeFor(source: string) {
  if (source === 'EXP-08') return 'Additional signal. In our test (EXP-08) this limit found fewer unusual days than the fixed limit on crypto, and more on forex and mutual funds, with more false alarms there.'
  return `Additional signal · not validated. The limit’s settings ${source === 'provisional' ? 'are provisional' : `were fixed in ${source}`}; it never changes the anomaly score or the risk score.`
}

function Figures({ data, date, focus, alert, changes }: { data: Intelligence; date: string; focus: Assessment | null; alert: MarketAlert | null; changes?: ResultChanges | null }) {
  const { market: { latest }, capabilities: caps } = data
  const isLatest = date === data.current_assessment.trading_date
  const day = data.adaptive?.status === 'ok' ? data.adaptive.series.find((d) => d.date === date) : undefined
  const limit = isLatest && data.adaptive?.status === 'ok' ? data.adaptive.current.limit : day?.limit ?? null
  const notScored = focus?.anomaly.score_status === 'not_scored'
  const severity = focus?.anomaly.severity ?? alert?.severity, score = focus?.anomaly.anomaly_score ?? alert?.score, risk = focus?.risk ?? alert?.risk
  const reachable = focus?.risk.max_reachable
  return <div className="ws-state" role="group" aria-label="Key figures">
    <Metric label="Anomaly score" value={notScored ? 'Not scored' : <Changed name="score" changes={isLatest ? changes : null}>{fmtScore(score)} · {severity}</Changed>} sub={notScored ? 'an input is missing' : `fixed limit ${fmtScore(data.anomaly.threshold)}`} tone={notScored ? 'neutral' : severityTone(severity ?? '')} />
    <Metric label="Own limit" value={<Changed name="limit" changes={isLatest ? changes : null}>{fmtScore(limit)}</Changed>} sub="from the asset’s own past" />
    {notScored || !risk ? <Metric label="Risk" value="n/a" sub="this day could not be scored" tone="neutral" /> : <Metric label="Risk" value={<Changed name="risk" changes={isLatest ? changes : null}>{fmtRiskScore(risk.score)} · {risk.level}</Changed>} sub={typeof reachable === 'number' && reachable < 100 ? `Without news the highest possible score is ${fmtRiskScore(reachable)}` : 'of 100, not a probability'} tone={riskTone(risk.level)} />}
    {isLatest && <>
      <Metric label="Behaviour" value={<Changed name="behaviour" changes={changes}>{LEVEL_TEXT[data.fingerprint.level] ?? data.fingerprint.level}</Changed>} sub={`deviation ${fmtScore(data.fingerprint.score)}`} tone={fingerprintTone(data.fingerprint.level)} />
      <Metric label="20-day volatility" value={caps.value_kind === 'yield' ? 'n/a' : <Changed name="volatility" changes={changes}>{fmtPctAbs(latest.volatility_20)}</Changed>} />
      {caps.has_volume ? <Metric label="Volume" value={fmtCompact(latest.volume)} sub={latest.volume_ratio ? `${latest.volume_ratio.toFixed(2)}× 20-day mean` : undefined} /> : <Metric label="Volume" value="n/a" sub="not provided for this asset class" />}
    </>}
  </div>
}

// The answer first: was this day unusual for the asset, and why, in plain words. Every number behind it is one click away.
export function VerdictBar({ data, date = data.current_assessment.trading_date, focus = data.current_assessment, alert = null, changes }: { data: Intelligence; date?: string; focus?: Assessment | null; alert?: MarketAlert | null; changes?: ResultChanges | null }) {
  const words = verdictWords(data, date, focus, alert)
  const isLatest = date === data.current_assessment.trading_date
  const ready = data.adaptive?.status === 'ok' ? data.adaptive : null
  const Icon = ICON[words.state] ?? CircleHelp
  return <section className={`verdict tone-${words.tone}`} aria-label={isLatest ? 'Verdict for the latest day' : 'Verdict for the selected day'} data-state={words.state}>
    <Icon size={26} aria-hidden="true" className="verdict-icon" />
    <div className="verdict-text">
      <p className="eyebrow">{isLatest ? 'Latest day' : 'Alert day'} · <DayLabel date={date} /></p>
      <p className="verdict-headline">{words.headline}</p>
      <p className="verdict-reason">{words.reason}</p>
      {words.outside && <p className="verdict-run">{words.outside}</p>}
      <details className="disclosure verdict-numbers"><summary>Show the numbers</summary>
        <Figures data={data} date={date} focus={focus} alert={alert} changes={changes} />
        {words.state !== 'below_fixed_only' && <p className="note">State of the day: {STATE_TEXT[words.state]}. {isLatest && ready ? readable(ready.verdict.detail) : ''}</p>}
        {focus && words.state !== 'not_scored' && <p className="note">{readable(focus.explanation.why)}</p>}
      </details>
      {ready && <p className="verdict-notice">{noticeFor(ready.limit_method.settings_source)}</p>}
    </div>
  </section>
}
