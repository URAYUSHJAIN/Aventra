import { useEffect, useRef, useState } from 'react'
import { ArrowUp, ChevronDown } from 'lucide-react'
import { AlertCard, scoreLimits } from '../components/adaptive/AlertCard'
import { TRIGGER_TEXT } from '../components/adaptive/common'
import { ScoreBar } from '../components/adaptive/ScoreBar'
import { Badge, severityTone, type Tone } from '../components/common/Badge'
import { Button } from '../components/common/Button'
import { ErrorState, LoadingState } from '../components/intelligence/StateViews'
import { useApiResource } from '../hooks/useApiResource'
import { getAlerts } from '../services/alertsApi'
import { useAlertStream, type AlertConnection } from '../hooks/useAlertStream'
import type { MarketAlert } from '../types/api'
import { fmtDate } from '../utils/format'
import { cryptoListing } from '../utils/listing'

const CONNECTION: Record<AlertConnection, { text: string; tone: Tone }> = {
  connecting: { text: 'Connecting', tone: 'neutral' }, live: { text: 'Live', tone: 'positive' }, reconnecting: { text: 'Reconnecting', tone: 'warning' }, polling: { text: 'Checking every 30 s', tone: 'info' },
}
const LIMIT = 100      // the most the API returns
const READ_MS = 3_000      // a new alert counts as read after it has been on screen this long
const SEVERITIES = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
const utc = (date: string) => new Date(`${date}T00:00:00Z`)
const monthName = (date: string) => new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(utc(date))
const dayName = (date: string) => new Intl.DateTimeFormat(undefined, { day: '2-digit', month: 'short', timeZone: 'UTC' }).format(utc(date))
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

interface Filters { instrument: string | null; severity: string | null }
const readFilters = (): Filters => {
  const query = new URLSearchParams(window.location.search), severity = query.get('severity')?.toUpperCase() ?? null
  return { instrument: query.get('instrument'), severity: severity && SEVERITIES.includes(severity) ? severity : null }
}
const matches = (a: MarketAlert, { instrument, severity }: Filters) => (!instrument || a.instrument_id === instrument) && (!severity || a.severity === severity)

/** Other listings of the same crypto asset that raised an alert on the same day. They are separate alerts, not duplicates. */
function sameDayListings(alert: MarketAlert, alerts: MarketAlert[]) {
  const own = cryptoListing(alert.instrument_id)
  return own ? alerts.filter((a) => a.trading_date === alert.trading_date && a.instrument_id !== alert.instrument_id && cryptoListing(a.instrument_id)?.base === own.base) : []
}

function AlertRow({ alert, fresh, open, others, onToggle, onRead }: { alert: MarketAlert; fresh: boolean; open: boolean; others: MarketAlert[]; onToggle: () => void; onRead: (id: string) => void }) {
  const row = useRef<HTMLLIElement>(null)
  const id = alert.alert_id
  useEffect(() => {
    if (!fresh || !row.current) return
    let timer: ReturnType<typeof setTimeout> | undefined
    const seen = (visible: boolean) => { clearTimeout(timer); if (visible) timer = setTimeout(() => onRead(id), READ_MS) }
    if (typeof IntersectionObserver === 'undefined') { seen(true); return () => clearTimeout(timer) }
    const observer = new IntersectionObserver((entries) => seen(entries[entries.length - 1].isIntersecting))
    observer.observe(row.current)
    return () => { clearTimeout(timer); observer.disconnect() }
  }, [fresh, id, onRead])
  const venue = cryptoListing(alert.instrument_id)?.venue
  const [first, ...more] = alert.triggers
  return <li ref={row} className={`alert-row${open ? ' is-open' : ''}${fresh ? ' is-fresh' : ''}${alert.withdrawn ? ' is-withdrawn' : ''}`}>
    <div className="alert-row-head">
      <h3><button type="button" id={`row-${id}`} aria-expanded={open} aria-controls={open ? `more-${id}` : undefined} aria-describedby={`facts-${id}`} onClick={onToggle}><time dateTime={alert.trading_date}>{dayName(alert.trading_date)}</time> <span>{alert.name}</span></button></h3>
      <div className="alert-row-facts" id={`facts-${id}`}>
        <p className="alert-row-listing">{alert.symbol}{venue && <> · <b>{venue}</b></>}{others.length > 0 && <> · {others.length} other listing{others.length > 1 ? 's' : ''}</>}</p>
        <p className="alert-row-why">{first ? capital(TRIGGER_TEXT[first.name] ?? first.label) : 'No reason stored'}{more.length > 0 && <small> +{more.length} more</small>}</p>
        {alert.score !== null ? <ScoreBar score={alert.score} limits={scoreLimits(alert)} compact /> : <span className="note">not scored</span>}
        <span className="alert-row-tags">{alert.withdrawn && <Badge>withdrawn</Badge>}{fresh && !alert.withdrawn && <Badge tone="info">new</Badge>}<Badge tone={severityTone(alert.severity)}>{alert.severity}</Badge></span>
      </div>
      <ChevronDown size={18} aria-hidden="true" className="alert-row-chevron" />
    </div>
    {open && <div className="alert-row-more" id={`more-${id}`}>
      {others.length > 0 && <p className="note">The same asset also raised an alert on this day at {others.map((o) => `${cryptoListing(o.instrument_id)?.venue} (${o.symbol})`).join(' and ')}. Each listing has its own prices and is analysed separately.</p>}
      <AlertCard alert={alert} named={false} level={3} />
    </div>}
  </li>
}

export function AlertsPage() {
  const list = useRef<HTMLDivElement>(null)
  const { alerts: loaded, waiting, status, error, connection, fresh, retry, release, settle } = useAlertStream({ limit: LIMIT, hold: () => (list.current?.getBoundingClientRect().top ?? 0) < 0 })
  const [filters, setFilters] = useState(readFilters)
  const [toggled, setToggled] = useState<Record<string, boolean>>({})
  const [lead, setLead] = useState<{ key: string; id: string } | null>(null)      // the row that starts open; a later arrival does not take its place
  const [target, setTarget] = useState<string | null>(null)

  // The list holds the newest alerts of all instruments. When it is full, the chosen instrument may have older ones, so they are read as well.
  const wanted = loaded.length >= LIMIT ? filters.instrument : null
  const { state: extra, reload } = useApiResource((signal) => (wanted ? getAlerts({ instrument: wanted, limit: LIMIT, signal }) : Promise.resolve(null)), [wanted])
  const known = new Set(loaded.map((a) => a.alert_id)), older = wanted && extra.status === 'success' ? (extra.data?.alerts ?? []).filter((a) => a.instrument_id === wanted && !known.has(a.alert_id)) : []
  const alerts = older.length ? [...loaded, ...older].sort((a, b) => b.trading_date.localeCompare(a.trading_date)) : loaded

  const change = (next: Partial<Filters>) => {
    const all = { ...filters, ...next }, url = new URL(window.location.href)
    for (const [key, value] of Object.entries(all)) if (value) url.searchParams.set(key, value); else url.searchParams.delete(key)
    window.history.replaceState(null, '', url)
    setFilters(all)
  }
  const shown = alerts.filter((a) => matches(a, filters))
  const key = `${filters.instrument}|${filters.severity}`
  if (shown.length > 0 && lead?.key !== key) setLead({ key, id: shown[0].alert_id })
  const isOpen = (id: string) => toggled[id] ?? id === lead?.id

  const showWaiting = () => {
    const [newest] = release()
    if (!newest) return
    if (!matches(newest, filters)) change({ instrument: null, severity: null })
    setTarget(newest.alert_id)
  }
  useEffect(() => {
    if (!target) return
    list.current?.scrollIntoView?.()
    document.getElementById(`row-${target}`)?.focus({ preventScroll: true })
    setTarget(null)
  }, [target])

  const instruments = [...new Map(alerts.map((a) => [a.instrument_id, a])).values()].sort((a, b) => a.name.localeCompare(b.name) || a.instrument_id.localeCompare(b.instrument_id))
  const inInstrument = alerts.filter((a) => matches(a, { ...filters, severity: null }))
  const months: Array<{ name: string; items: MarketAlert[] }> = []
  for (const a of shown) { const name = monthName(a.trading_date), last = months[months.length - 1]; if (last?.name === name) last.items.push(a); else months.push({ name, items: [a] }) }
  const newest = [...waiting, ...alerts].find((a) => fresh.has(a.alert_id))
  const state = CONNECTION[connection]
  return <main id="main" className="page page-alerts"><div className="wrap">
    <header className="page-intro"><p className="eyebrow">ALERTS</p><h1 className="display-title">Unusual days, <em>with their reasons.</em></h1>
      <p className="section-intro">An alert appears when an analysis finishes. Aventra analyses daily data, so this is not a tick-by-tick feed.</p></header>
    <div className="alerts-bar"><Badge tone={state.tone}>{state.text}</Badge><span className="note">Newest day first. Analysing an instrument adds its alerts here.</span></div>
    <p className="sr-only" aria-live="polite">{newest ? `New alert: ${newest.name}, ${fmtDate(newest.trading_date)}.` : ''}</p>
    {status === 'loading' && <LoadingState message="Loading stored alerts…" hint={null} />}
    {status === 'error' && <ErrorState message={error ?? 'Alerts could not be loaded.'} onRetry={retry} />}
    {status === 'ready' && error && <p className="state-inline" role="status">The last check failed: {error} The alerts below may be out of date.</p>}
    {status === 'ready' && alerts.length === 0 && <div className="alerts-empty"><p>No alerts are stored yet. Analyse an instrument and its unusual days will be listed here.</p><Button href="/intelligence">Choose an instrument</Button></div>}
    {alerts.length > 0 && <>
      <div className="alert-filters">
        <label>Instrument <select value={filters.instrument ?? ''} onChange={(e) => change({ instrument: e.target.value || null })}>
          <option value="">All instruments</option>
          {filters.instrument && !instruments.some((a) => a.instrument_id === filters.instrument) && <option value={filters.instrument}>{filters.instrument}</option>}
          {instruments.map((a) => { const venue = cryptoListing(a.instrument_id)?.venue; return <option key={a.instrument_id} value={a.instrument_id}>{a.name}{venue ? ` (${venue})` : ''}</option> })}
        </select></label>
        <div role="group" aria-label="Filter by severity">
          <button type="button" className="chip-button" aria-pressed={!filters.severity} onClick={() => change({ severity: null })}>All {inInstrument.length}</button>
          {SEVERITIES.map((s) => <button type="button" key={s} className="chip-button" aria-pressed={filters.severity === s} onClick={() => change({ severity: filters.severity === s ? null : s })}>{capital(s.toLowerCase())} {inInstrument.filter((a) => a.severity === s).length}</button>)}
        </div>
        <p className="note" role="status">{shown.length === alerts.length ? `${alerts.length} alert${alerts.length === 1 ? '' : 's'}.` : `${shown.length} of ${alerts.length} alerts.`}{loaded.length >= LIMIT && !wanted && ` Only ${LIMIT} alerts are loaded. Choose an instrument to see all of its alerts.`}</p>
      </div>
      <div className="alert-list" ref={list}>
        {waiting.length > 0 && <div className="alerts-waiting"><button type="button" onClick={showWaiting}><ArrowUp size={14} aria-hidden="true" /> {waiting.length} new alert{waiting.length > 1 ? 's' : ''}</button></div>}
        {wanted && extra.status === 'loading' && <LoadingState message="Loading the alerts of this instrument…" hint={null} />}
        {wanted && extra.status === 'error' && <ErrorState message={extra.error} onRetry={reload} />}
        {shown.length === 0 && (!wanted || extra.status === 'success') && <div className="alerts-empty"><p>No stored alert matches these filters.</p><Button variant="secondary" onClick={() => change({ instrument: null, severity: null })}>Show all alerts</Button></div>}
        {months.map((month) => <section key={month.name} aria-label={month.name}><h2 className="alert-month">{month.name}</h2>
          <ul>{month.items.map((a) => <AlertRow key={a.alert_id} alert={a} fresh={fresh.has(a.alert_id)} open={isOpen(a.alert_id)} others={sameDayListings(a, alerts)} onRead={settle}
            onToggle={() => setToggled((previous) => ({ ...previous, [a.alert_id]: !isOpen(a.alert_id) }))} />)}</ul></section>)}
      </div>
    </>}
  </div></main>
}
