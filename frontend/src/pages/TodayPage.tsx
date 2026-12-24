import { useState } from 'react'
import { ArrowRight, Star } from 'lucide-react'
import { Button } from '../components/common/Button'
import { Skeleton, SkeletonBlock } from '../components/common/Skeleton'
import { ErrorState } from '../components/intelligence/StateViews'
import { NewSinceVisit } from '../components/today/NewSinceVisit'
import { TodayRowItem } from '../components/today/TodayRowItem'
import { useApiResource } from '../hooks/useApiResource'
import { useWatched } from '../hooks/useWatched'
import { getToday } from '../services/todayApi'
import type { TodayRow } from '../types/api'
import { ASSET_CLASS_LABEL, fmtDateTime } from '../utils/format'
import { startVisit } from '../utils/watch'

const readClass = () => new URLSearchParams(window.location.search).get('class')
const WATCHED = 'watched'      // the filter for starred assets, next to the asset classes
const isCurrent = (row: TodayRow) => row.freshness.status === 'current'

export function TodayPage() {
  const watch = useWatched()
  const [since] = useState(startVisit)
  const { state, reload } = useApiResource((signal) => getToday(signal), [])
  const [chosen, setChosen] = useState(readClass)
  const data = state.data
  const all = data ? [...data.ranked, ...data.without_limit] : []
  const classes = [...new Set(all.map((r) => r.asset_class))].sort()
  const filter = chosen === WATCHED ? WATCHED : classes.find((c) => c === chosen) ?? null
  const watched = (r: TodayRow) => watch.ids.includes(r.instrument_id)
  const inClass = (rows: TodayRow[]) => rows.filter((r) => !filter || (filter === WATCHED ? watched(r) : r.asset_class === filter))
  const ranked = inClass(data?.ranked ?? []), current = ranked.filter(isCurrent), older = ranked.filter((r) => !isCurrent(r)), unranked = inClass(data?.without_limit ?? [])
  const unusual = current.filter((r) => r.unusual).length

  const choose = (next: string | null) => {
    const url = new URL(window.location.href)
    if (next) url.searchParams.set('class', next); else url.searchParams.delete('class')
    window.history.replaceState(null, '', url)
    setChosen(next)
  }
  const list = (rows: TodayRow[]) => <ol className="today-list">{rows.map((r) => <TodayRowItem key={r.instrument_id} row={r} action={<button type="button" className="today-star" aria-pressed={watched(r)} aria-label={`Watch ${r.short_name} (${r.symbol})`} onClick={() => watch.toggle(r.instrument_id)}><Star size={18} aria-hidden="true" /></button>} />)}</ol>

  return <main id="main" className="page page-today"><div className="wrap">
    <header className="page-intro"><p className="eyebrow">TODAY</p><h1 className="display-title">Which assets are unusual <em>for themselves?</em></h1>
      <p className="section-intro">Each asset is compared with its own past, not with the others. Ranked by the score of its latest day divided by its own adaptive limit: from 1.00× the day reaches that limit.</p></header>
    {state.status === 'error' && <ErrorState message={data ? `${state.error} The list below may be out of date.` : state.error} onRetry={reload} />}
    {!data && state.status === 'loading' && <Skeleton label="Loading the stored analyses…"><div className="today-list">{[0, 1, 2, 3, 4].map((i) => <div className="today-row" key={i}><SkeletonBlock width="60%" height="18px" /><SkeletonBlock width="50px" height="18px" /><SkeletonBlock height="8px" /><SkeletonBlock width="80%" height="14px" /><SkeletonBlock width="90px" height="14px" /></div>)}</div></Skeleton>}
    {data && data.analysed === 0 && <div className="alerts-empty"><p>No analysis is stored yet. Analyse an asset and it will be ranked here.</p><Button href="/intelligence">Choose an asset</Button></div>}
    {data && data.analysed > 0 && <>
      <section className="today-since" aria-labelledby="today-since"><h2 id="today-since">New since your last visit</h2><NewSinceVisit watched={watch.ids} since={since} />
        {!watch.stored && <p className="note" role="status">This browser blocks storage, so the stars are forgotten when you close the page.</p>}</section>
      <div className="today-bar">
        <div role="group" aria-label="Filter by asset class">
          <button type="button" className="chip-button" aria-pressed={!filter} onClick={() => choose(null)}>All {all.length}</button>
          <button type="button" className="chip-button" aria-pressed={filter === WATCHED} onClick={() => choose(filter === WATCHED ? null : WATCHED)}><Star size={12} aria-hidden="true" /> Watched {all.filter(watched).length}</button>
          {classes.map((c) => <button type="button" key={c} className="chip-button" aria-pressed={filter === c} onClick={() => choose(filter === c ? null : c)}>{ASSET_CLASS_LABEL[c] ?? c} {all.filter((r) => r.asset_class === c).length}</button>)}
        </div>
        <p className="note" role="status"><b>{unusual || 'None'} of {current.length}</b> ranked assets with current data {unusual === 1 ? 'is' : 'are'} unusual for {unusual === 1 ? 'itself' : 'themselves'}.</p>
      </div>
      <p className="today-legend" aria-hidden="true"><span><i className="key-score" />score</span><span><i className="key-own" />own adaptive limit</span><span><i className="key-fixed" />fixed limit</span></p>
      {current.length > 0 ? <section aria-label="Ranked assets">{list(current)}</section> : <p className="today-none">{filter === WATCHED && inClass(all).length === 0 ? 'No asset is starred yet. Use the star in front of a row.' : 'No ranked asset here has current data.'}</p>}
      {older.length > 0 && <section aria-labelledby="today-older"><h2 id="today-older">Older data</h2><p className="note">Newer days of these assets are missing here, so they are ranked only among themselves. Analyse an asset again to update it.</p>{list(older)}</section>}
      {unranked.length > 0 && <section aria-labelledby="today-unranked"><h2 id="today-unranked">Not ranked</h2><p className="note">These assets have no adaptive limit for their latest day.</p>{list(unranked)}</section>}
      <footer className="today-method"><p>{data.method.unusual} The ranking is a sorting aid, not a probability, and it is not validated. It is not financial advice.</p>
        <p>Stored results of finished analyses, read {fmtDateTime(data.generated_at)}. Opening this page starts no analysis.</p>
        <p className="today-links"><a className="text-link" href="/alerts">All alerts <ArrowRight size={14} aria-hidden="true" /></a><a className="text-link" href="/replay">Replay known events <ArrowRight size={14} aria-hidden="true" /></a></p></footer>
    </>}
  </div></main>
}
