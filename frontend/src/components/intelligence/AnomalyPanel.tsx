import type { Assessment, Intelligence, MarketAlert } from '../../types/api'
import { fmtDate, fmtLevel, fmtScore } from '../../utils/format'
import { DayLabel } from '../adaptive/common'
import { Badge, severityTone } from '../common/Badge'
import { Panel } from '../common/Panel'
import { LineChart } from './LineChart'

// What each score measures (ml/anomaly/statistical.py, ml/fingerprint/baseline.py, ml/anomaly/detectors.py). All run from 0 to 1 and are not z values.
const DETECTORS: Array<[keyof Assessment['anomaly']['scores'], string, string]> = [['statistical', 'Statistical z-score', 'return, volume and range against the last 20 observations'], ['fingerprint', 'Behavioural fingerprint', 'all signals against up to 120 earlier observations'], ['isolation_forest', 'Isolation Forest', 'how easily this day separates from earlier days']]

/** `focus` is null on an alert day without a stored assessment; the panel then keeps the chart and says what is missing. */
export function AnomalyPanel({ data, focus, date, alert, onFocus, id }: { data: Intelligence; focus: Assessment | null; date: string; alert?: MarketAlert | null; onFocus?: (date: string) => void; id?: string }) {
  const anomaly = focus?.anomaly
  const notScored = anomaly?.score_status === 'not_scored'
  const severity = anomaly?.severity ?? alert?.severity
  const score = anomaly ? anomaly.anomaly_score : alert?.score
  const noForest = data.models.isolation_forest?.status === 'not_permitted'
  const detectors = noForest ? DETECTORS.filter(([key]) => key !== 'isolation_forest') : DETECTORS
  const actions = focus?.corporate_actions ?? []
  const kind = data.capabilities.value_kind === 'price' ? 'Price' : data.capabilities.value_kind === 'nav' ? 'NAV' : 'Series'
  return <Panel id={id} className="panel-anomaly" eyebrow="PRICE & ANOMALY DETECTION" titleId="anomaly-title" title={<>{kind} with detected anomalies · <DayLabel date={date} /></>}
    aside={<>{notScored || !severity ? <Badge>Not scored</Badge> : <Badge tone={severityTone(severity)}>{severity}</Badge>}<small className="panel-aside-note">{notScored ? 'see the note below' : `score ${fmtScore(score)}`}</small></>}>
    <LineChart onSelect={onFocus} ariaLabel={`${data.symbol} daily series over the scoring window with flagged anomalies marked`} format={(v) => fmtLevel(v, data.capabilities.value_kind, data.asset.currency)}
      focusLabel={date} points={data.market.series.map((p) => ({ label: p.date, value: p.close, highlight: p.is_anomaly }))} />
    {anomaly && !notScored && <><div className="detectors">{detectors.map(([key, label, what]) => <div key={key} className="detector"><span>{label}</span><strong>{fmtScore(anomaly.scores[key])}</strong><i aria-hidden="true"><b style={{ width: `${(anomaly.scores[key] ?? 0) * 100}%` }} /></i><small>{what}</small></div>)}
      <div className="detector"><span>Detector agreement</span><strong>{fmtScore(anomaly.model_agreement)}</strong><i aria-hidden="true"><b style={{ width: `${anomaly.model_agreement * 100}%` }} /></i><small>1.00 when {noForest ? 'both' : 'all three'} give the same score</small></div></div>
      <p className="note detector-why">Why they can differ: the z-score check compares return, volume and range with the last 20 observations only and stays at 0.00 until one is more than 2 standard deviations away. The fingerprint looks back up to 120 observations, so after some wild weeks it can still call a day unusual that the first check does not.</p>
      <h3>Signals outside their usual range</h3>
    {anomaly.contributing_features.length > 0 ? <ul className="feature-list">{anomaly.contributing_features.map((f) => <li key={f.feature}>{f.explanation}</li>)}</ul>
      : <p className="empty-note">No behavioural dimension deviated beyond 2 robust standard deviations in this session.</p>}</>}
    {!anomaly && <p className="empty-note">The detector values were not stored for this day: it did not reach the fixed limit.</p>}
    {notScored && <p className="empty-note">{actions.some((a) => a.treatment === 'estimated') ? 'This day is not scored because its price cannot be compared with the day before.' : 'This day could not be scored because an input is missing.'}</p>}
    {actions.map((a) => <p className="state-inline" key={`${a.date}-${a.purpose}`}>{a.description}</p>)}
    <div className="flagged"><h3>Flagged sessions ({data.anomaly.flagged_count}) · threshold {data.anomaly.threshold}</h3>
      {data.events.length === 0 ? <p className="empty-note">No session in the scoring window ({fmtDate(data.anomaly.window.start)} – {fmtDate(data.anomaly.window.end)}) reached the threshold.</p>
        : <div className="flagged-chips">{data.events.map((e) => <button type="button" key={e.event_id} className={e.trading_date === date ? 'is-active' : ''} aria-pressed={e.trading_date === date} onClick={() => onFocus?.(e.trading_date)}>
          {fmtDate(e.trading_date)} <b className={`text-${severityTone(e.anomaly.severity)}`}>{e.anomaly.severity}</b></button>)}</div>}
    </div>
    {data.anomaly.change_points.change_points.length > 0 && <p className="note">Retrospective regime boundaries (PELT, uses the whole window): {data.anomaly.change_points.change_points.map((d) => fmtDate(d)).join(', ')}.</p>}
    <p className="note">{noForest ? 'Isolation Forest is not used: the terms of this data source do not allow fitting a model on its data.' : `Isolation Forest is fitted only on sessions before ${fmtDate(data.anomaly.window.start)}.`} Thresholds are uncalibrated defaults.</p>
  </Panel>
}
