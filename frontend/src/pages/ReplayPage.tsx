import { useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { Skeleton, SkeletonBlock } from '../components/common/Skeleton'
import { ErrorState } from '../components/intelligence/StateViews'
import { ReplayPlayer } from '../components/today/ReplayPlayer'
import { useApiResource } from '../hooks/useApiResource'
import { getReplay, getReplays } from '../services/replayApi'
import type { ReplayEvent, ReplayList } from '../types/api'
import { fmtDate } from '../utils/format'

const GROUPS: Array<{ id: ReplayEvent['group']; label: string }> = [{ id: 'act', label: 'Policy, political, legal and corporate acts' }, { id: 'shock', label: 'Market shocks' }, { id: 'census', label: 'Yen interventions (complete list)' }]
const DEFAULT_EVENT = 'A01'

/** The count over all events, with the count that chance alone would give when the file holds it. */
function Summary({ data: { summary: { available, rules }, observations_before: n } }: { data: ReplayList }) {
  const { events_with_signal_before: before, expected_by_chance: chance, events_with_signal_on_the_day: onDay } = rules.any
  return <div className="replay-summary"><p><b>In {before} of {available} events</b> a signal appeared in the {n} observations before the event day.{' '}
    {chance === null ? 'How many would appear by chance is not computed.' : <>By chance about <b>{chance.toFixed(1)}</b> would be expected, because signals also appear in periods without a documented event{before <= chance ? '. So these signals did not announce the events' : ''}.</>}</p>
    <p>On the event day itself at least one of the three signals (fixed limit, adaptive limit, build-up) appeared in {onDay} of {available}. Aventra describes unusual days after they end; it does not forecast them.</p></div>
}

function Chosen({ id, data }: { id: string; data: ReplayList }) {
  const { state, reload } = useApiResource((signal) => getReplay(id, signal), [id])
  if (state.status === 'error') return <ErrorState message={state.error} onRetry={reload} />
  return state.data ? <ReplayPlayer key={id} event={state.data} fixedLimit={data.fixed_limit} /> : <Skeleton label="Loading the event…" className="replay-loading"><SkeletonBlock height="420px" /></Skeleton>
}

export function ReplayPage() {
  const { state, reload } = useApiResource((signal) => getReplays(signal), [])
  const [chosen, setChosen] = useState(() => new URLSearchParams(window.location.search).get('event') ?? DEFAULT_EVENT)
  const data = state.data
  const events = data?.events ?? []
  const id = (events.find((e) => e.id === chosen) ?? events.find((e) => e.id === DEFAULT_EVENT) ?? events[0])?.id
  const choose = (next: string) => {
    const url = new URL(window.location.href)
    url.searchParams.set('event', next)
    window.history.replaceState(null, '', url)
    setChosen(next)
  }
  return <main id="main" className="page page-replay"><div className="wrap">
    <header className="page-intro"><p className="eyebrow">EVENT REPLAY</p><h1 className="display-title">What did Aventra say <em>before it happened?</em></h1>
      <p className="section-intro">Choose a documented event and step through the days before it. Each value was calculated as of its own day, with models fitted on earlier data only.</p></header>
    {state.status === 'error' && <ErrorState message={state.error} onRetry={reload} />}
    {!data && state.status === 'loading' && <Skeleton label="Loading the documented events…"><SkeletonBlock height="420px" /></Skeleton>}
    {data && !id && <p className="today-none">No documented event is stored.</p>}
    {data && id && <>
      <Summary data={data} />
      <label className="replay-choice">Event <select value={id} onChange={(e) => choose(e.target.value)}>{GROUPS.map((g) => <optgroup key={g.id} label={g.label}>{events.filter((e) => e.group === g.id).map((e) =>
        <option key={e.id} value={e.id}>{fmtDate(e.date)} · {e.title}{e.status === 'ok' ? '' : ' (no replay)'}</option>)}</optgroup>)}</select></label>
      <Chosen id={id} data={data} />
      <footer className="today-method"><p><b>How chance is estimated.</b> {data.chance_method}</p><ul>{data.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
        <p>Only scores are stored here, no prices. These limits are not validated. This is not financial advice.</p>
        <p className="today-links"><a className="text-link" href="/research">Research and evaluation <ArrowRight size={14} aria-hidden="true" /></a><a className="text-link" href="/today">Unusual today <ArrowRight size={14} aria-hidden="true" /></a></p></footer>
    </>}
  </div></main>
}
