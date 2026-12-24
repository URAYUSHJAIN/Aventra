import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { RefreshCw, Search } from 'lucide-react'
import { useApiResource } from '../../hooks/useApiResource'
import { changesText, useResultChanges, type ResultChanges } from '../../hooks/useResultChanges'
import { useSectionSpy } from '../../hooks/useScrollSpy'
import { getIntelligence } from '../../services/intelligenceApi'
import type { AnalysisPending, Assessment, Intelligence, MarketAlert } from '../../types/api'
import { ASSET_CLASS_LABEL, fmtBp, fmtDate, fmtDateTime, fmtLevel, fmtPct } from '../../utils/format'
import { AlertCard } from '../adaptive/AlertCard'
import { DayCursorProvider } from '../adaptive/DayCursor'
import { DayPicker, alertDays } from '../adaptive/DayPicker'
import { ReportActions } from '../adaptive/ReportActions'
import { Changed, VerdictBar } from '../adaptive/VerdictBar'
import { changeTone } from '../common/Badge'
import { ErrorBoundary } from '../common/ErrorBoundary'
import { AnalysisSkeleton, useDelayed } from '../common/Skeleton'
import { CompanyLink } from '../company/CompanyLink'
import { GlobalSearch } from '../search/GlobalSearch'
import { PeerContext } from '../today/PeerContext'
import { SectionsProvider, useSections } from './AnalysisSections'
import { DataUnavailableState, SourceBadge } from './StateViews'

const ID_PATTERN = /^[A-Za-z0-9:&^._-]{1,80}$/

function initialId(): string | null {
  const params = new URLSearchParams(window.location.search)
  const raw = params.get('id') ?? params.get('symbol')      // ?symbol= kept for v0.1 links (resolves to an NSE listing)
  return raw && ID_PATTERN.test(raw) ? raw : null
}

function initialDay(): string | null {
  const raw = new URLSearchParams(window.location.search).get('day')
  return raw && /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : null
}

/** `focus` is null for an alert day that has no stored assessment (correlation, risk components and evidence were not computed for it). */
export interface WorkspaceContext { data: Intelligence; date: string; latestDate: string; focus: Assessment | null; alert: MarketAlert | null; alertCard: ReactNode; changes: ResultChanges | null; setDay: (date: string | null) => void; rerun: () => void }
export interface WorkspaceSection { id: string; label: string; when?: (data: Intelligence, focus: Assessment | null, alert: MarketAlert | null) => boolean }

/** What the wait is for. The hint appears only when it takes long. */
function Loading({ name, pending }: { name: string | null; pending: AnalysisPending | null }) {
  const slow = useDelayed(5_000)
  const label = !pending ? 'Loading analysis…' : pending.job.status === 'queued' ? 'Waiting for a worker to start the analysis…' : 'Fetching real data and running the analysis…'
  return <AnalysisSkeleton name={name} label={label} hint={slow ? `The first analysis of an asset can take up to a minute.${pending ? ` Job #${pending.job.id}.` : ''}` : undefined} />
}

/** Section links; on phones a select, because twelve tabs do not fit. */
function SectionNav({ sections, reveal }: { sections: WorkspaceSection[]; reveal: (id: string) => void }) {
  const [active, choose] = useSectionSpy(sections.map((s) => s.id))
  const track = useRef<HTMLDivElement>(null)
  useEffect(() => {      // only the track scrolls; scrollIntoView could move the page
    const box = track.current, link = box?.querySelector<HTMLElement>('[aria-current]')
    if (box && link) box.scrollLeft = link.offsetLeft - (box.clientWidth - link.offsetWidth) / 2
  }, [active])
  const jump = (id: string) => { window.history.replaceState(null, '', `#${id}`); choose(id); reveal(id) }
  return <nav className="ws-tabs" aria-label="Analysis sections">
    <div className="ws-tabs-track" ref={track}>{sections.map((s) => <a key={s.id} href={`#${s.id}`} aria-current={active === s.id ? 'true' : undefined} onClick={() => reveal(s.id)}>{s.label}</a>)}</div>
    <label className="ws-jump"><span>Jump to</span><select value={active} onChange={(e) => jump(e.target.value)}>{sections.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</select></label>
  </nav>
}

// Instrument selection (search) + pipeline loading, shared by the dashboard and the four capability pages.
// `intro`: the page's own opening. It is shown until an instrument is chosen; after that the answer comes first and the page keeps a hidden h1.
export function IntelligenceWorkspace({ children, sections = [], intro }: { children: (context: WorkspaceContext) => ReactNode; sections?: WorkspaceSection[]; intro?: ReactNode }) {
  const [instrumentId, setInstrumentId] = useState<string | null>(initialId)
  const [chosenName, setChosenName] = useState<string | null>(null)
  const [selectedDay, setSelectedDay] = useState<string | null>(initialDay)      // null = the latest day
  const [waiting, setWaiting] = useState<{ id: string; pending: AnalysisPending } | null>(null)
  const [stored, setStored] = useState<{ id: string; result: Intelligence } | null>(null)      // the last result, sent with the 202 answer
  const requested = useRef(false)
  const { state, reload, refresh } = useApiResource(async (signal, force) => {
    if (!instrumentId) throw new Error('no-instrument')
    setWaiting(null)
    return getIntelligence(instrumentId, { refresh: force, signal, onPending: (pending) => {
      setWaiting({ id: instrumentId, pending })
      if (pending.previous_result) setStored({ id: instrumentId, result: pending.previous_result })
    } })
  }, [instrumentId])

  useEffect(() => {
    if (!instrumentId) return
    const url = new URL(window.location.href)
    url.searchParams.delete('symbol')
    url.searchParams.set('id', instrumentId)
    if (selectedDay) url.searchParams.set('day', selectedDay); else url.searchParams.delete('day')
    window.history.replaceState(null, '', url)
  }, [instrumentId, selectedDay])
  const chooseInstrument = (item: { instrument_id: string; name: string }) => { requested.current = false; setInstrumentId(item.instrument_id); setChosenName(item.name); setSelectedDay(null) }
  const rerun = () => { requested.current = true; refresh() }

  // Both are tied to the instrument on the address line, so another instrument's result can never stand under this name.
  const data = state.data ?? (stored?.id === instrumentId ? stored.result : undefined)
  const loading = state.status === 'loading'
  const pending = loading && waiting?.id === instrumentId ? waiting.pending : null
  const changes = useResultChanges(data)
  const days = useMemo(() => (data ? alertDays(data) : []), [data])
  const latestDate = data?.current_assessment.trading_date ?? ''
  const known = selectedDay !== null && days.some((d) => d.date === selectedDay)
  const date = known ? selectedDay : latestDate
  const focus = !data ? null : date === latestDate ? data.current_assessment : data.events.find((e) => e.trading_date === date) ?? null
  const alert = (data?.adaptive?.status === 'ok' && data.adaptive.alerts.find((a) => a.trading_date === date)) || null
  const shownSections = data ? sections.filter((s) => s.when?.(data, focus, alert) ?? true) : []
  const folds = useSections(data?.instrument_id)

  if (!instrumentId) {
    return <>{intro}<div className="workspace"><div className="ws-start">
      <Search size={20} aria-hidden="true" className="ws-start-icon" />
      <h2>Search for any instrument</h2>
      <p>Stocks, ETFs, REITs, bonds, indices, mutual funds, forex and crypto, analysed only when a legitimate data provider can supply real data.</p>
      <GlobalSearch autoFocus size="large" onSelect={chooseInstrument} />
    </div></div></>
  }

  const latest = data?.market.latest
  const caps = data?.capabilities
  const currency = data?.asset.currency
  const valueLabel = caps?.value_kind === 'nav' ? 'NAV' : caps?.value_kind === 'yield' ? 'Yield' : caps?.value_kind === 'reference_rate' ? 'Reference rate' : 'Close'
  const change = caps?.value_kind === 'yield' ? { text: fmtBp(latest?.change_bp), value: latest?.change_bp } : { text: fmtPct(latest?.return_1), value: latest?.return_1 }
  const resetKey = `${data?.run_id}|${date}`
  const alertCard = data && alert && <AlertCard alert={alert} linked={false} actions={<ReportActions data={data} alert={alert} assessment={focus} />} />
  return <div className={`workspace${intro ? ' is-answer-first' : ''}`} aria-busy={loading}>
    {intro && <h1 className="sr-only">Is this asset unusual, and why?</h1>}
    <div className="ws-toolbar">
      <GlobalSearch compact onSelect={chooseInstrument} placeholder="Switch instrument…" />
      <button type="button" className="chip-button ws-rerun" onClick={rerun} disabled={loading}><RefreshCw size={13} className={loading ? 'spinning' : ''} aria-hidden="true" /><span className="ws-rerun-text">Re-run<span> analysis</span></span></button>
    </div>
    {state.status === 'error' && <DataUnavailableState error={state.cause} message={state.error} onRetry={reload} />}
    {loading && !data && <Loading key={instrumentId} name={chosenName} pending={pending} />}
    {data && state.status !== 'success' && <p className="ws-older" role="status">Showing the result of {fmtDateTime(data.generated_at, data.asset.timezone)}; {loading ? `a new analysis is ${pending?.job.status === 'queued' ? 'waiting to start' : 'running'}.` : 'the new analysis did not finish.'}</p>}
    {data && !loading && changes && <p className="ws-older is-done" role="status">{changesText(changes, requested.current)}</p>}
    {data && latest && caps && <SectionsProvider value={folds}>
      <header className="ws-identity" id="overview">
        <div className="ws-id">
          <h2>{data.asset.name}</h2>
          <div className="ws-tags"><span className={`class-badge class-${data.asset.asset_class}`}>{ASSET_CLASS_LABEL[data.asset.asset_class] ?? data.asset.asset_class}</span>
            {data.asset.exchange && <span className="ws-tag">{data.asset.exchange}</span>}<SourceBadge source={data.data_source.market} /><CompanyLink instrumentId={data.instrument_id} assetClass={data.asset.asset_class} /></div>
        </div>
        <div className="ws-quote">
          <span className="ws-quote-label">{valueLabel} · {fmtDate(latest.trading_date)}</span>
          <strong><Changed name="close" changes={changes}>{fmtLevel(latest.close, caps.value_kind, currency)}</Changed></strong>
          <span className={`ws-change text-${changeTone(change.value)}`}><Changed name="change" changes={changes}>{change.text}</Changed></span>
        </div>
      </header>
      <ErrorBoundary resetKey={resetKey} message="The verdict could not be shown. The panels below are not affected."><VerdictBar data={data} date={date} focus={focus} alert={alert} changes={changes} /></ErrorBoundary>
      {intro && <ErrorBoundary resetKey={resetKey} fallback={() => <></>}><PeerContext instrumentId={data.instrument_id} day={date} /></ErrorBoundary>}
      {selectedDay && !known && selectedDay !== latestDate && <p className="ws-older" role="status">{fmtDate(selectedDay)} is not an alert day in this result, so the latest day is shown.</p>}
      <div className={`ws-sticky${shownSections.length ? '' : ' has-no-tabs'}`}>
        {shownSections.length > 0 && <SectionNav sections={shownSections} reveal={folds.reveal} />}
        <DayPicker latest={latestDate} inProgress={data.adaptive?.status === 'ok' && data.adaptive.current.in_progress} days={days} selected={date} onSelect={setSelectedDay} />
      </div>
      {!sections.length && alertCard}
      <DayCursorProvider key={data.run_id} day={date}>{children({ data, date, latestDate, focus, alert, alertCard, changes, setDay: setSelectedDay, rerun })}</DayCursorProvider>
      <footer className="ws-meta">
        <p className="note">Generated {fmtDateTime(data.generated_at, data.asset.timezone)}. {data.data_source.market.notes?.map((note) => `${note} `)}{data.data_source.market.attribution} {data.disclaimer}</p>
        <details className="disclosure"><summary>Technical details</summary>
          <p className="note">Instrument {data.instrument_id} · feature set {data.feature_set} · pipeline v{data.pipeline_version} · run {data.run_id} · {Object.entries(data.versions).filter(([, v]) => v).map(([k, v]) => `${k} ${v}`).join(' · ')}</p></details>
      </footer>
    </SectionsProvider>}
  </div>
}
