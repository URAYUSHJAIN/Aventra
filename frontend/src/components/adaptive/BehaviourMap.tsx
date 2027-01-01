import { useEffect, useRef, useState, type ComponentType } from 'react'
import { ChevronLeft, ChevronRight, Pause, Play, Undo2 } from 'lucide-react'
import type { Adaptive, AdaptiveDay, AdaptiveReady, DeviationMetric } from '../../types/api'
import { useReducedMotion } from '../../hooks/useReducedMotion'
import { fmtDate, fmtScore } from '../../utils/format'
import { outsideRun, outsideRunText } from '../../utils/trajectory'
import { Badge } from '../common/Badge'
import { Panel } from '../common/Panel'
import { ContributionBars } from './AttributionPanel'
import { AdaptiveUnavailable, DayLabel, NotValidatedBadge } from './common'
import type { BehaviourTunnel } from './BehaviourTunnel'
import { useDayCursor } from './DayCursor'
import { MapPlot } from './MapPlot'

const TRAIL_DAYS = 10
const STEP_MS = 280, REDUCED_STEP_MS = 600, SIGNAL_REST_MS = 600
type Tunnel = ComponentType<Parameters<typeof BehaviourTunnel>[0]>
const METRIC_TEXT: Record<DeviationMetric['status'], string> = { ok: '', insufficient_history: 'Not enough earlier days for this metric.', not_scored: 'This day has a missing input, so it was not scored.', disabled: 'Not used for this result.', failed: 'Could not be computed for this run.' }
/** A metric without a value or a limit was not compared with anything, so it is neither within nor beyond. */
const isEvaluated = (m: DeviationMetric) => m.status === 'ok' && m.value !== null && m.limit !== null
const placeText = (day: AdaptiveDay | undefined) => (!day || day.x === null || day.y === null ? 'no map position (an input is missing)' : day.outside ? 'outside the normal region' : 'inside the normal region')

/** Play, step and slide through the days. The reader starts it, so it also plays with reduced motion: slower, one still picture per day. */
function Replay({ series }: { series: AdaptiveDay[] }) {
  const { day, cursor, replay, setReplay, reset } = useDayCursor()
  const reduced = useReducedMotion()
  const [playing, setPlaying] = useState(false)
  const [fast, setFast] = useState(false)
  const [said, setSaid] = useState('')      // for screen readers: only when a replay stops or a step button is used
  const box = useRef<HTMLDivElement>(null)
  const last = series.length - 1
  const found = series.findIndex((d) => d.date === (replay ?? cursor))
  const index = found < 0 ? last : found
  const describe = (i: number) => `${fmtDate(series[i].date)}, ${placeText(series[i])}`
  useEffect(() => { setPlaying(false); setSaid('') }, [day])
  const position = useRef(index)
  position.current = index
  useEffect(() => {
    if (!playing) return
    const pace = reduced ? REDUCED_STEP_MS : fast ? STEP_MS / 2 : STEP_MS
    let timer: ReturnType<typeof setTimeout>
    const wait = () => {
      const rest = series[position.current].triggers.length > 0 ? Math.max(pace, SIGNAL_REST_MS) : pace
      timer = setTimeout(() => {
        const next = Math.min(last, position.current + 1)
        position.current = next
        setReplay(series[next].date)
        if (next < last) wait()
        else { setPlaying(false); setSaid(`${fmtDate(series[last].date)}, ${placeText(series[last])}`) }
      }, rest)
    }
    wait()
    return () => clearTimeout(timer)
  }, [playing, reduced, fast, last, series, setReplay])
  useEffect(() => {      // nobody watches a replay that is off screen or in a hidden tab
    if (!playing) return
    const stop = () => setPlaying(false)
    const onHidden = () => { if (document.visibilityState === 'hidden') stop() }
    document.addEventListener('visibilitychange', onHidden)
    const figure = box.current?.parentElement
    const observer = typeof IntersectionObserver === 'undefined' || !figure ? null : new IntersectionObserver((entries) => { if (!entries[entries.length - 1].isIntersecting) stop() })
    if (figure) observer?.observe(figure)
    return () => { document.removeEventListener('visibilitychange', onHidden); observer?.disconnect() }
  }, [playing])
  const go = (next: number) => { const i = Math.min(last, Math.max(0, next)); setPlaying(false); setReplay(series[i].date); return i }
  const step = (by: number) => setSaid(describe(go(index + by)))
  const toggle = () => { setSaid(playing ? describe(index) : ''); if (!playing && index >= last) setReplay(series[0].date); setPlaying(!playing) }
  const away = replay !== null && replay !== day
  const back = () => { setPlaying(false); reset(); setSaid(`Back to ${fmtDate(day)}`) }
  return <div ref={box} role="group" aria-label="Replay the days" onKeyDown={(e) => { if (e.key === 'Escape' && away) back() }}>
    <div className="replay">
      <button type="button" className="icon-button" onClick={toggle} aria-label={playing ? 'Pause replay' : 'Play replay'}>{playing ? <Pause size={15} aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}</button>
      <button type="button" className="icon-button" onClick={() => step(-1)} disabled={index <= 0} aria-label="Previous day"><ChevronLeft size={16} aria-hidden="true" /></button>
      <input type="range" min={0} max={last} value={index} onChange={(e) => go(Number(e.target.value))} aria-label="Replay day" aria-valuetext={describe(index)} />
      <button type="button" className="icon-button" onClick={() => step(1)} disabled={index >= last} aria-label="Next day"><ChevronRight size={16} aria-hidden="true" /></button>
      <output aria-live="off">{fmtDate(series[index].date)}</output>
      <span className="sr-only" aria-live="polite">{said}</span>
    </div>
    <div className="replay-more">
      {!reduced && <button type="button" className="chip-button" aria-pressed={fast} onClick={() => setFast(!fast)}>2× speed</button>}
      {away && <button type="button" className="chip-button" onClick={back}><Undo2 size={13} aria-hidden="true" /> Back to {fmtDate(day)}</button>}
    </div>
  </div>
}

function Metrics({ adaptive, day, latestDate }: { adaptive: AdaptiveReady; day: AdaptiveDay | undefined; latestDate: string }) {
  const { deviations } = adaptive
  const isLatest = day?.date === latestDate
  const evaluated = deviations.metrics.filter(isEvaluated)
  if (deviations.status !== 'ok') return <p className="empty-note">The deviation metrics are unavailable{deviations.reason && !/^[a-z_]+$/.test(deviations.reason) ? `: ${deviations.reason}` : ''}.</p>
  return <div className="metrics">
    <h3>How far from normal · {day ? fmtDate(day.date) : 'n/a'}</h3>
    <ul>{deviations.metrics.map((m) => {
      const percentile = isLatest ? m.percentile : day?.[`${m.name}_percentile`] ?? null
      const off = m.status === 'disabled' || m.status === 'failed' || m.status === 'insufficient_history' || (isLatest && m.status !== 'ok')
      return <li key={m.name} className={isLatest && m.beyond_limit ? 'is-beyond' : ''}>
        <div className="metric-row"><strong>{m.label}</strong>{isLatest && isEvaluated(m) && <Badge tone={m.beyond_limit ? 'elevated' : 'neutral'}>{m.beyond_limit ? 'beyond its limit' : 'within its limit'}</Badge>}</div>
        {off || percentile === null ? <p className="note">{off ? METRIC_TEXT[m.status] : 'No value for this day.'}</p> : <>
          <i className="percentile" aria-hidden="true"><b style={{ width: `${percentile * 100}%` }} /></i>
          <p className="metric-numbers">higher than on <b>{Math.round(percentile * 100)}%</b> of earlier days{isLatest && <> · value {fmtScore(m.value)}, limit {fmtScore(m.limit)}</>}</p></>}
        <p className="note">{m.note}</p>
      </li>
    })}</ul>
    {isLatest ? <p className="note">{evaluated.length === 0 ? 'No metric could be evaluated for this day.' : `${evaluated.filter((m) => m.beyond_limit).length} of ${evaluated.length} evaluated metrics beyond their limits; ${deviations.consensus_min} are needed for a signal.`}</p> : <p className="note">Values and limits are given for the latest day only.</p>}
    {deviations.excluded_dimensions.length > 0 && <p className="note">Left out because the series is almost flat: {deviations.excluded_dimensions.map((d) => d.replace(/_/g, ' ')).join(', ')}.</p>}
  </div>
}

function Body({ adaptive, latestDate, date }: { adaptive: AdaptiveReady; latestDate: string; date: string }) {
  const { cursor, replay, setHover, setReplay } = useDayCursor()
  const [Tunnel, setTunnel] = useState<Tunnel | null>(null)      // three.js is fetched only when the reader asks for this view
  const [view, setView] = useState<'map' | 'loading' | 'tunnel' | 'leaving'>('map')
  const [supported, setSupported] = useState(() => typeof WebGL2RenderingContext !== 'undefined')
  const [failed, setFailed] = useState<'device' | 'load' | null>(null)
  const fail = () => { setSupported(false); setFailed('device'); setView('map') }
  const notLoaded = () => { setFailed('load'); setView('map') }      // the button stays, so the reader can try again
  const showTunnel = () => {
    if (Tunnel) { setView('tunnel'); return }
    setView('loading'); setFailed(null)
    import('./BehaviourTunnel').then((module) => { setTunnel(() => module.BehaviourTunnel); setView((v) => (v === 'loading' ? 'tunnel' : v)) }).catch(notLoaded)
  }
  const showMap = () => setView((v) => (v === 'tunnel' || v === 'leaving' ? 'leaving' : 'map'))
  const { trajectory, series, deviations } = adaptive
  const index = series.findIndex((d) => d.date === cursor)
  const day = index >= 0 ? series[index] : undefined
  const ready = trajectory.status === 'ok' && trajectory.region && trajectory.axes && trajectory.axes.length >= 2 && series.length > 0
  const vae = deviations.vae_model
  const run = outsideRun(series, cursor), inTunnel = ready && (view === 'tunnel' || view === 'leaving')
  return <>
    <div className={`map-layout${inTunnel ? ' is-tunnel' : ''}`}>
      <div className="map-side">
        {ready ? <>
          <p className="adaptive-lead">{day ? <><b>{fmtDate(day.date)}:</b> {run ? outsideRunText(series, run) : placeText(day)}.</> : 'This day is outside the map window.'}</p>
          {supported && <div className="map-views" role="group" aria-label="View of the behaviour map">
            <button type="button" aria-pressed={view === 'map' || view === 'leaving'} onClick={showMap}>Map</button>
            <button type="button" aria-pressed={view === 'tunnel' || view === 'loading'} aria-busy={view === 'loading'} onClick={showTunnel}>Through time</button>
          </div>}
          {failed && <p className="note" role="status">{failed === 'device' ? 'The view through time could not be shown on this device.' : 'The view through time could not be loaded. Check the connection and try again.'} The map shows the same days.</p>}
          {inTunnel && Tunnel ? <Tunnel series={series} region={trajectory.region!} axes={[trajectory.axes![0].label, trajectory.axes![1].label]} day={cursor} progress={replay ?? date} leaving={view === 'leaving'}
            onHover={setHover} onPick={setReplay} onLeft={() => setView('map')} onFail={fail} /> : <><figure className="map-figure">
            <span className="map-axis-y">{trajectory.axes![1].label}</span>
            <MapPlot days={series} region={trajectory.region!} path={index >= 0 ? series.slice(Math.max(0, index - TRAIL_DAYS + 1), index + 1) : []} marker={day ?? null} onHover={setHover} drawKey={date}
              label={`Behaviour map. Across: ${trajectory.axes![0].label}. Up: ${trajectory.axes![1].label}. ${day ? `${fmtDate(day.date)} is ${placeText(day)}.` : ''}`} />
            <figcaption className="map-axis-x">{trajectory.axes![0].label}</figcaption>
          </figure>
          <ul className="chart-legend" aria-label="Map legend"><li><i className="key key-region" aria-hidden="true" />Normal region ({Math.round(trajectory.region!.share * 100)}% of earlier days)</li><li><i className="key key-trail" aria-hidden="true" />Last {TRAIL_DAYS} days</li><li><i className="key key-now" aria-hidden="true" />Selected day</li><li><i className="key key-outside" aria-hidden="true" />Outside the region</li></ul></>}
          <Replay series={series} />
          {typeof trajectory.plane_share === 'number' && trajectory.plane_share < 0.5 && <p className="state-inline">The map shows only {Math.round(trajectory.plane_share * 100)}% of the latest day’s deviation. The day may be further from normal than it looks here.</p>}
        </> : <p className="empty-note" role="status">The behaviour map is unavailable{trajectory.reason && !/^[a-z_]+$/.test(trajectory.reason) ? `: ${trajectory.reason.replace(/\.$/, '')}` : ' for this result'}.</p>}
      </div>
      <Metrics adaptive={adaptive} day={day} latestDate={latestDate} />
    </div>
    {deviations.mahalanobis_contributions.length > 0 && <details className="disclosure"><summary>What moved the Mahalanobis distance on the latest day</summary>
      <ContributionBars label="Contribution to the squared Mahalanobis distance" items={deviations.mahalanobis_contributions.map((c) => ({ ...c, key: c.feature }))} noun="distance" /></details>}
    {ready && <p className="note">A day outside the normal region is not an alert by itself; the limits decide that. The region was fitted once, on the days before this window, so it is the same for every day shown. Each axis combines several behaviours; the caption names the two that weigh most.{` Together the two axes cover ${Math.round((trajectory.axes![0].explained + trajectory.axes![1].explained) * 100)}% of the variation on earlier days.`}{vae ? ` The autoencoder was trained on ${vae.n_train.toLocaleString()} earlier days.` : ''}</p>}
  </>
}

export function BehaviourMap({ adaptive, date, latestDate, id, onRerun }: { adaptive: Adaptive | undefined; date: string; latestDate: string; id?: string; onRerun?: () => void }) {
  return <Panel id={id} className="panel-map" eyebrow="BEHAVIOUR MAP" titleId="map-title" title={<>Where the asset is, compared with its normal · <DayLabel date={date} /></>} aside={<NotValidatedBadge />}>
    {adaptive?.status === 'ok' ? <Body adaptive={adaptive} latestDate={latestDate} date={date} /> : <AdaptiveUnavailable adaptive={adaptive} what="The behaviour map" onRerun={onRerun} />}
  </Panel>
}
