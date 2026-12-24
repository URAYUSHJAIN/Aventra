import { useEffect, useMemo, useState } from 'react'
import { ChevronLeft, ChevronRight, ExternalLink, Pause, Play } from 'lucide-react'
import type { ReplayDay, ReplayDetail, ReplayReady, ReplayRule } from '../../types/api'
import { fmtDate, fmtScore } from '../../utils/format'
import { DayCursorProvider, useDayCursor } from '../adaptive/DayCursor'
import { ScoreBar } from '../adaptive/ScoreBar'
import { Badge } from '../common/Badge'
import { LineChart } from '../intelligence/LineChart'

type Ready = ReplayReady & { days: ReplayDay[] }
const STEP_MS = 700
const RULE: Record<ReplayRule, string> = { fixed_threshold: 'above the fixed limit', adaptive_limit: 'above the adaptive limit', escalation: 'build-up reached its alert limit' }
const percent = (share: number) => `${Math.round(share * 100)} %`
const countOf = (n: number) => `${n} observation${n === 1 ? '' : 's'}`

export const placeOf = (offset: number) => (offset === 0 ? 'Event day' : `${countOf(Math.abs(offset))} ${offset < 0 ? 'before' : 'after'} the event`)
const rulesText = (signals: ReplayRule[]) => signals.map((s) => RULE[s]).join(', ')

/** What the stored days say about the event, without suggesting that a signal announced it. */
export function outcomeText(event: Ready) {
  const { days, first_offset: first } = event.before.any, total = -event.days[0].offset
  const own = event.days.find((d) => d.offset === 0)!, next = event.days.find((d) => d.offset === 1)
  const onDay = own.signals.length ? `The event day itself was flagged: ${rulesText(own.signals)}.` : next?.signals.length ? `The event day was not flagged; the next observation was: ${rulesText(next.signals)}.` : 'The event day and the next observation were not flagged either.'
  if (days === 0 || first === null) return { lead: 'No signal came before this event.', more: `None of the ${total} observations before it reached a limit. ${onDay}` }
  const chance = event.chance.any
  return {
    lead: `A signal appeared on ${days} of the ${total} observations before this event, first on ${fmtDate(event.days.find((d) => d.offset === first)!.date)}.`,
    more: `This does not mean that it announced the event.${chance === null ? '' : ` In the ${event.chance_rows} earlier observations of this instrument, ${percent(chance)} of all periods of ${total} observations also contain a signal.`} ${onDay}`,
  }
}

function Player({ event, fixedLimit }: { event: Ready; fixedLimit: number }) {
  const { replay, day, setReplay, setHover } = useDayCursor()
  const [playing, setPlaying] = useState(false)
  const { days } = event, last = days.length - 1
  const index = Math.max(0, days.findIndex((d) => d.date === (replay ?? day)))
  const now = days[index], running = playing && index < last
  const go = (to: number) => { setHover(null); setReplay(days[Math.min(last, Math.max(0, to))].date) }
  useEffect(() => {
    if (!running) { setPlaying(false); return }      // the end was reached: choosing an earlier day must not start it again
    const timer = setTimeout(() => setReplay(days[index + 1].date), STEP_MS)
    return () => clearTimeout(timer)
  }, [running, index, days, setReplay])
  const step = (to: number) => { setPlaying(false); go(to) }
  const eventIndex = days.findIndex((d) => d.offset === 0)
  const points = useMemo(() => days.map((d) => ({ label: d.date, value: d.score, lower: 0, upper: d.adaptive_limit, highlight: d.signals.length > 0 })), [days])
  const text = now.signals.length ? `Signal: ${rulesText(now.signals)}` : 'No signal'

  return <>
    <div className="replay-day" role="group" aria-label="The chosen day">
      <div className="replay-when"><p>{placeOf(now.offset)}</p><time dateTime={now.date}>{fmtDate(now.date)}</time><Badge tone={now.signals.length ? 'elevated' : 'neutral'}>{now.signals.length ? 'Signal' : 'No signal'}</Badge>{now.signals.length > 0 && <small>{rulesText(now.signals)}</small>}</div>
      <div className="replay-values">
        <div><h3>Score of the day</h3>{now.score === null ? <p className="note">Not scored.</p>
          : <ScoreBar score={now.score} limits={[{ kind: 'fixed', value: fixedLimit }, ...(now.adaptive_limit === null ? [] : [{ kind: 'adaptive' as const, value: now.adaptive_limit }])]} />}</div>
        <div><h3>Build-up over several days</h3>{now.escalation === null ? <p className="note">Not available.</p>
          : <div className="score-track" role="img" aria-label={`Build-up level ${fmtScore(now.escalation)}; alert limit 1.00`}><i><b style={{ width: `${Math.min(100, now.escalation / 1.5 * 100)}%` }} /><span style={{ left: `${100 / 1.5}%` }} /></i><p><b>{fmtScore(now.escalation)}</b> level · alert limit 1.00</p></div>}</div>
      </div>
    </div>
    <div className="replay-controls">
      <input type="range" min={0} max={last} value={index} onChange={(e) => step(Number(e.target.value))} aria-label="Observation" aria-valuetext={`${placeOf(now.offset)}, ${fmtDate(now.date)}. ${text}`} />
      <div>
        <button type="button" className="chip-button" onClick={() => step(index - 1)} disabled={index === 0}><ChevronLeft size={16} aria-hidden="true" /> Previous</button>
        <button type="button" className="chip-button" onClick={() => step(index + 1)} disabled={index === last}>Next <ChevronRight size={16} aria-hidden="true" /></button>
        <button type="button" className="chip-button" onClick={() => { if (!running && index === last) go(0); setPlaying(!running) }}>{running ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />} {running ? 'Pause' : 'Play'}</button>
        <button type="button" className="chip-button" onClick={() => step(eventIndex)} disabled={index === eventIndex}>Event day</button>
      </div>
    </div>
    <LineChart points={points} focusLabel={event.observation} height={200} bandLabel="up to the adaptive limit" rangeText={(_, upper) => `adaptive limit ${upper}`} highlightText="signal" ariaLabel={`Score of ${countOf(days.length)} around the event. The vertical line marks the event day.`} />
  </>
}

export function ReplayPlayer({ event, fixedLimit }: { event: ReplayDetail; fixedLimit: number }) {
  const outcome = event.status === 'ok' ? outcomeText(event) : null
  return <section className="panel replay-panel" aria-labelledby="replay-title">
    <header><p className="eyebrow">{event.instrument_name} · {event.id}</p><h2 id="replay-title">{event.title}</h2>
      <p><time dateTime={event.date}>{fmtDate(event.date)}</time>{event.status === 'ok' && event.observation !== event.date && <> (no market data on this date; first observation after it: {fmtDate(event.observation)})</>} · <a className="text-link" href={event.source} target="_blank" rel="noreferrer">Source <ExternalLink size={13} aria-hidden="true" /></a></p></header>
    {event.status === 'ok' && outcome
      ? <><div className="replay-outcome"><strong>{outcome.lead}</strong><p>{outcome.more}</p></div>
        <DayCursorProvider key={event.id} day={event.days[0].date}><Player event={event} fixedLimit={fixedLimit} /></DayCursorProvider></>
      : <p className="replay-outcome" role="status"><strong>No replay for this event.</strong> {event.reason}</p>}
  </section>
}
