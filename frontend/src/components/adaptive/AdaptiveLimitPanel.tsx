import { useRef, useState, type RefObject } from 'react'
import { RotateCcw } from 'lucide-react'
import type { Adaptive, AdaptiveDay, AdaptiveReady } from '../../types/api'
import { useFirstVisible } from '../../hooks/useFirstVisible'
import { fmtDate, fmtPctAbs, fmtScore } from '../../utils/format'
import { Panel } from '../common/Panel'
import { AdaptiveUnavailable, DayLabel, NotValidatedBadge, REGIME_TEXT, STATE_TEXT, TRIGGER_TEXT } from './common'
import { useDayCursor } from './DayCursor'

const W = 1000, H = 100      // stretched to the container; strokes keep their width
const share = (value: number) => `${(value * 100).toFixed(1)}%`

/** Line path through the known values; a missing day leaves a gap. */
function linePath(values: Array<number | null>) {
  let path = '', open = false
  values.forEach((v, i) => { if (v === null) { open = false; return } path += `${open ? 'L' : 'M'}${(((i + 0.5) / values.length) * W).toFixed(1)} ${((1 - v) * H).toFixed(2)}`; open = true })
  return path
}
/** The limit is one value per day, so it is drawn as steps. */
function stepPath(values: Array<number | null>) {
  let path = '', open = false
  values.forEach((v, i) => { if (v === null) { open = false; return } const y = ((1 - v) * H).toFixed(2); path += `${open ? 'L' : 'M'}${((i / values.length) * W).toFixed(1)} ${y}L${(((i + 1) / values.length) * W).toFixed(1)} ${y}`; open = true })
  return path
}
const regimeRuns = (series: AdaptiveDay[]) => series.reduce<Array<{ regime: AdaptiveDay['regime']; days: number }>>((runs, d) => { const last = runs[runs.length - 1]; if (last?.regime === d.regime) last.days++; else runs.push({ regime: d.regime, days: 1 }); return runs }, [])

function daySentence(day: AdaptiveDay, fixed: number) {
  if (day.score === null) return 'This day could not be scored.'
  const versus = (limit: number) => (day.score! >= limit ? 'at or above' : 'below')
  return day.limit === null ? `Score ${fmtScore(day.score)}, ${versus(fixed)} the fixed limit of ${fmtScore(fixed)}. No adaptive limit for this day.`
    : `Score ${fmtScore(day.score)}, ${versus(day.limit)} the adaptive limit of ${fmtScore(day.limit)} and ${versus(fixed)} the fixed limit of ${fmtScore(fixed)}.`
}

function ScoreChart({ series, fixed, plot }: { series: AdaptiveDay[]; fixed: number; plot: RefObject<HTMLDivElement | null> }) {
  const { date: cursor, setHover, setReplay, reset } = useDayCursor()
  const [ref, seen] = useFirstVisible<HTMLDivElement>()
  const n = series.length
  const index = series.findIndex((d) => d.date === cursor)
  const day = index >= 0 ? series[index] : null
  const left = (i: number) => `${((i + 0.5) / n) * 100}%`
  const at = (clientX: number, box: DOMRect) => series[Math.min(n - 1, Math.max(0, Math.floor(((clientX - box.left) / (box.width || 1)) * n)))].date
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') { reset(); return }
    const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -20, PageUp: 20, Home: -n, End: n }[event.key]
    if (step === undefined) return
    event.preventDefault()
    setHover(null)
    setReplay(series[Math.min(n - 1, Math.max(0, (index < 0 ? n - 1 : index) + step))].date)
  }
  return <div className={`limit-chart${seen ? ' is-seen' : ''}`} ref={ref}>
    <div className="limit-axis" aria-hidden="true"><span style={{ top: 0 }}>1.0</span><span style={{ top: '50%' }}>0.5</span><span style={{ top: '100%' }}>0</span></div>
    <div className="limit-plot" ref={plot} role="slider" tabIndex={0} aria-label="Day in the score chart" aria-valuemin={1} aria-valuemax={n} aria-valuenow={Math.max(index, 0) + 1}
      aria-valuetext={day ? `${fmtDate(day.date)}. ${daySentence(day, fixed)}` : undefined} onKeyDown={onKeyDown}
      onPointerMove={(e) => setHover(at(e.clientX, e.currentTarget.getBoundingClientRect()))} onPointerLeave={() => setHover(null)} onClick={(e) => setReplay(at(e.clientX, e.currentTarget.getBoundingClientRect()))}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
        <line className="chart-grid" x1={0} x2={W} y1={0} y2={0} /><line className="chart-grid" x1={0} x2={W} y1={H / 2} y2={H / 2} /><line className="chart-grid" x1={0} x2={W} y1={H} y2={H} />
        <line className="limit-fixed" x1={0} x2={W} y1={(1 - fixed) * H} y2={(1 - fixed) * H} />
        <path className="chart-series" d={linePath(series.map((d) => d.score))} />
      </svg>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true" className="limit-adaptive-layer"><path className="limit-adaptive" d={stepPath(series.map((d) => d.limit))} /></svg>
      {series.map((d, i) => (d.score !== null && (d.triggers.includes('fixed_threshold') || d.triggers.includes('adaptive_limit')) ? <i key={d.date} aria-hidden="true" className={`limit-dot${d.triggers.includes('fixed_threshold') ? '' : ' only-adaptive'}`} style={{ left: left(i), top: `${(1 - d.score) * 100}%` }} /> : null))}
      {day && <><i aria-hidden="true" className="limit-cursor" style={{ left: left(index) }} />{day.score !== null && <i aria-hidden="true" className="limit-cursor-dot" style={{ left: left(index), top: `${(1 - day.score) * 100}%` }} />}</>}
    </div>
    <div className="regime-strip" aria-hidden="true">{regimeRuns(series).map((run, i) => <i key={i} className={`regime-${run.regime}`} style={{ flexGrow: run.days }} />)}</div>
    <p className="chart-caption limit-dates"><span>{fmtDate(series[0].date)}</span><span>market state below the chart</span><span>{fmtDate(series[n - 1].date)}</span></p>
  </div>
}

function DayTable({ series, fixed }: { series: AdaptiveDay[]; fixed: number }) {
  const [open, setOpen] = useState(false)
  return <details className="disclosure" onToggle={(e) => setOpen(e.currentTarget.open)}><summary>Show as a table ({series.length} days)</summary>
    {open && <div className="day-table"><table className="data-table"><caption className="sr-only">Score and limits for each day, newest first. Fixed limit {fmtScore(fixed)}.</caption>
      <thead><tr><th scope="col">Day</th><th scope="col">Score</th><th scope="col">Adaptive limit</th><th scope="col">Market state</th><th scope="col">Signals</th></tr></thead>
      <tbody>{[...series].reverse().map((d) => <tr key={d.date}><th scope="row">{fmtDate(d.date)}</th><td>{d.score === null ? 'not scored' : fmtScore(d.score)}</td><td>{fmtScore(d.limit)}</td><td>{REGIME_TEXT[d.regime]}</td><td>{d.triggers.map((t) => TRIGGER_TEXT[t] ?? t).join(', ') || 'none'}</td></tr>)}</tbody></table></div>}
  </details>
}

/** What set the latest limit: the asset's own scores and the market state, or the fixed minimum or maximum. */
function limitRule({ current, regime, limit_method: method }: AdaptiveReady) {
  const { limit } = current
  if (limit === null) return 'There is no adaptive limit for the latest day.'
  if (limit <= method.floor) return `The limit is at its minimum of ${fmtScore(method.floor)}. The minimum decided it, not the market state.`
  if (limit >= method.cap) return `The limit is at its maximum of ${fmtScore(method.cap)}. The maximum decided it, not the market state.`
  return method.regime_gain > 0 ? `The market state multiplies the limit by ${regime.limit_factor.toFixed(2)}.` : 'The market state does not change the limit.'
}

function Body({ adaptive, latestDate }: { adaptive: AdaptiveReady; latestDate: string }) {
  const { date: cursor, day: selected, replay, reset } = useDayCursor()
  const plot = useRef<HTMLDivElement>(null)
  const away = replay !== null && replay !== selected
  const { current, regime, limit_method: method, series } = adaptive
  const day = series.find((d) => d.date === cursor)
  const isLatest = cursor === latestDate
  const state = isLatest ? adaptive.verdict.state : adaptive.alerts.find((a) => a.trading_date === cursor)?.state
  const macro = regime.macro
  return <>
    <div className="limit-readout">
      <button type="button" className={`chip-button day-back${away ? '' : ' is-idle'}`} onClick={() => { reset(); plot.current?.focus({ preventScroll: true }) }}><RotateCcw size={13} aria-hidden="true" /> Back to {fmtDate(selected)}</button>
      <p className="adaptive-lead">{day ? <><b>{fmtDate(day.date)}{isLatest && current.in_progress ? ' (in progress)' : ''}.</b> {daySentence(day, current.fixed_limit)}</> : 'This day is outside the chart.'}</p>
      {day && <dl className="limit-facts">
        <div><dt>Market state</dt><dd className={day.regime === 'turbulent' ? 'text-warning' : undefined}>{REGIME_TEXT[day.regime]}</dd></div>
        <div><dt>20-day volatility</dt><dd>{day.volatility_rank === null ? 'n/a' : `higher than on ${Math.round(day.volatility_rank * 100)}% of earlier days`}</dd></div>
        <div><dt>{state ? 'State of the day' : 'Signals'}</dt><dd>{state ? STATE_TEXT[state] : day.triggers.map((t) => TRIGGER_TEXT[t] ?? t).join(', ') || 'none'}</dd></div>
      </dl>}
    </div>
    <ul className="chart-legend" aria-label="Chart legend">
      <li><i className="key key-score" aria-hidden="true" />Anomaly score</li><li><i className="key key-adaptive" aria-hidden="true" />Adaptive limit</li><li><i className="key key-fixed" aria-hidden="true" />Fixed limit {fmtScore(current.fixed_limit)}</li>
      <li><i className="key key-dot" aria-hidden="true" />Above the fixed limit</li><li><i className="key key-ring" aria-hidden="true" />Above the adaptive limit only</li>
    </ul>
    {series.length > 1 ? <ScoreChart series={series} fixed={current.fixed_limit} plot={plot} /> : <p className="empty-note">Not enough days to draw this chart.</p>}
    <ul className="chart-legend regime-legend" aria-label="Market state legend"><li><i className="key regime-calm" aria-hidden="true" />Calm</li><li><i className="key regime-normal" aria-hidden="true" />Normal</li><li><i className="key regime-turbulent" aria-hidden="true" />Turbulent</li></ul>
    <p className="limit-counts"><span>Days flagged in this window</span> fixed <b>{method.fixed_flags}</b> · adaptive <b>{method.adaptive_flags}</b> · only adaptive <b>{method.only_adaptive}</b> · only fixed <b>{method.only_fixed}</b></p>
    <p className="note">The adaptive limit comes from this asset’s own scores on the {method.window} days before each day{method.regime_gain > 0 ? ' and moves up when the market is turbulent and down when it is calm' : ''}. It never goes below {fmtScore(method.floor)} or above {fmtScore(method.cap)}. It aims at about {share(method.target_share)} of days; {method.alarm_share === null ? 'the share in this window is not known' : `in this window ${share(method.alarm_share)} were at or above it`}. This is a target, not a guarantee. {method.settings_source === 'provisional' ? 'Its settings are provisional.' : `Its settings were fixed in ${method.settings_source}.`} {adaptive.notice}</p>
    <details className="disclosure"><summary>Market state and macro context</summary>
      <p className="note">Today’s volatility over 20 days is {fmtPctAbs(regime.volatility)}, compared with {regime.observations} earlier days. {limitRule(adaptive)}</p>
      <p className="note">{macro.status === 'ok' ? <>{macro.name}: {macro.value ?? 'n/a'} on {fmtDate(macro.date)}{typeof macro.rank === 'number' ? `, higher than on ${Math.round(macro.rank * 100)}% of the compared days` : ''}. {macro.used_in_limit ? 'It is part of the limit.' : 'Shown as context only; it does not change the limit.'} {macro.attribution}</> : <>Macro stress index {macro.status === 'disabled' ? 'switched off on this server' : 'unavailable'}{macro.reason && !/^[a-z_]+$/.test(macro.reason) ? `: ${macro.reason}` : ''}. Only the asset’s own volatility is used.</>}</p>
    </details>
    {series.length > 0 && <DayTable series={series} fixed={current.fixed_limit} />}
  </>
}

// The deployed score against two limits: the fixed 0.65 and one that follows the asset's own past scores and the volatility of the period.
export function AdaptiveLimitPanel({ adaptive, date, latestDate, id, onRerun }: { adaptive: Adaptive | undefined; date: string; latestDate: string; id?: string; onRerun?: () => void }) {
  return <Panel id={id} className="panel-limit" eyebrow="ADAPTIVE LIMIT" titleId="limit-title" title={<>Is the score high for this asset? · <DayLabel date={date} /></>} aside={<NotValidatedBadge />}>
    {adaptive?.status === 'ok' ? <Body adaptive={adaptive} latestDate={latestDate} /> : <AdaptiveUnavailable adaptive={adaptive} what="The adaptive limit" onRerun={onRerun} />}
  </Panel>
}
