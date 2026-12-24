import { useEffect, useId, useRef, useState } from 'react'
import { Loader2, Search } from 'lucide-react'
import { searchInstruments } from '../../services/intelligenceApi'
import type { InstrumentSummary } from '../../types/api'
import { ASSET_CLASS_LABEL } from '../../utils/format'
import { Badge, type Tone } from '../common/Badge'
import { describeInstrument } from './describeInstrument'
import { useSlashFocus } from './useSlashFocus'

const DEBOUNCE_MS = 250
const SUGGESTIONS = ['BTC', 'USDINR']      // example search terms only; both have data without a provider key
const AVAILABILITY: Record<NonNullable<InstrumentSummary['availability']>, [Tone, string, string]> = {
  ready: ['positive', 'Ready', 'This server can load data for it'],
  needs_key: ['warning', 'Needs key', 'Its data provider needs a key that this server does not have'],
  unknown: ['neutral', 'Data unknown', 'The server does not know yet whether data is available'],
}

interface Results { query: string; items: InstrumentSummary[]; next: string | null; masterEmpty: boolean }

const plain = (text: string) => text.toUpperCase().replace(/[^A-Z0-9]/g, '')
/** Safe to open without looking at the list: the exact symbol, or the server's own recommendation. */
const isClearMatch = (item: InstrumentSummary, query: string) => item.recommended === true || (plain(query) !== '' && plain(item.symbol) === plain(query))

// Marks the typed letters at the start of words.
function Matched({ text, query }: { text: string; query: string }) {
  const words = query.split(/[^\p{L}\p{N}]+/u).filter(Boolean)
  const parts = words.length ? text.split(new RegExp(`(?<![\\p{L}\\p{N}])(${words.join('|')})`, 'iu')) : [text]
  return <>{parts.map((part, i) => (i % 2 ? <mark key={i}>{part}</mark> : part))}</>
}

// Search is Aventra's primary discovery mechanism: any instrument in the Instrument Master (synced from real listings).
export function GlobalSearch({ onSelect, placeholder = 'Search Bitcoin, USD/INR…', autoFocus = false, compact = false, size = 'default', initialQuery = '' }:
  { onSelect?: (item: InstrumentSummary) => void; placeholder?: string; autoFocus?: boolean; compact?: boolean; size?: 'default' | 'large'; initialQuery?: string }) {
  const [query, setQuery] = useState(initialQuery)
  const [results, setResults] = useState<Results | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState(initialQuery !== '')
  const [active, setActive] = useState(0)
  const [more, setMore] = useState<{ query: string; status: 'loading' | 'error' } | null>(null)
  const [earlyEnter, setEarlyEnter] = useState<string | null>(null)      // the text for which Enter was pressed before its results arrived
  const [attempt, setAttempt] = useState(0)      // raised to repeat a failed search
  const listId = useId()
  const box = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const moreButton = useRef<HTMLButtonElement>(null)
  useSlashFocus(input)
  const q = query.trim()

  useEffect(() => {
    setError(null)
    if (!q) { setResults(null); return }
    const controller = new AbortController()
    const timer = setTimeout(() => {
      searchInstruments(q, {}, null, controller.signal)
        .then((data) => { if (controller.signal.aborted) return; setResults({ query: q, items: data.items, next: data.next_cursor, masterEmpty: data.master_size === 0 }); setMore(null); setActive(0) })
        .catch((reason: unknown) => { if (controller.signal.aborted) return; setResults(null); setEarlyEnter(null); setError(reason instanceof Error ? reason.message : 'Search is unavailable.') })
    }, DEBOUNCE_MS)
    return () => { clearTimeout(timer); controller.abort() }
  }, [q, attempt])

  // Results belong to the query they were fetched for. Once the text changes they stay in place, dimmed, but can no longer be chosen.
  const pending = q !== '' && error === null && results?.query !== q
  const items = results && !pending && q ? results.items : []
  const stale = pending && results !== null && results.items.length > 0
  const shown = stale ? results.items : items
  const moreStatus = more?.query === results?.query ? more?.status : undefined
  const close = () => { setOpen(false); setEarlyEnter(null) }
  const choose = (item: InstrumentSummary) => {
    close()
    setQuery('')
    if (onSelect) onSelect(item)
    else window.location.assign(`/intelligence?id=${encodeURIComponent(item.instrument_id)}`)
  }

  useEffect(() => {
    if (earlyEnter === null || results?.query !== earlyEnter || q !== earlyEnter) return
    setEarlyEnter(null)
    if (results.items[0] && isClearMatch(results.items[0], earlyEnter)) choose(results.items[0])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [results])

  const loadMore = async () => {
    if (!results?.next || pending || moreStatus === 'loading') return
    const { query: asked, next: cursor } = results
    setMore({ query: asked, status: 'loading' })
    try {
      const data = await searchInstruments(asked, {}, cursor)
      if (!data.next_cursor && document.activeElement === moreButton.current) input.current?.focus()      // the button is about to disappear
      setResults((now) => (now?.query === asked && now.next === cursor ? { ...now, items: [...now.items, ...data.items], next: data.next_cursor } : now))
      setMore((now) => (now?.query === asked ? null : now))
    } catch { setMore((now) => (now?.query === asked ? { query: asked, status: 'error' } : now)) }
  }
  const moveTo = (index: number) => {
    setOpen(true)
    if (!items.length) return
    const next = Math.max(0, Math.min(index, items.length - 1))
    setActive(next)
    document.getElementById(`${listId}-${next}`)?.scrollIntoView?.({ block: 'nearest' })
  }
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key !== 'Enter') setEarlyEnter(null)
    if (event.key === 'ArrowDown') { event.preventDefault(); moveTo(open ? active + 1 : active) }
    else if (event.key === 'ArrowUp') { event.preventDefault(); moveTo(active - 1) }
    else if (event.key === 'Enter' && error !== null) { event.preventDefault(); setOpen(true); setAttempt((n) => n + 1) }
    else if (event.key === 'Enter' && pending) { event.preventDefault(); setOpen(true); setEarlyEnter(q) }
    else if (event.key === 'Enter' && open && items[active]) { event.preventDefault(); choose(items[active]) }
  }
  const onBlur = (event: React.FocusEvent) => {
    const windowLostFocus = event.relatedTarget === null && document.activeElement === event.target
    if (!windowLostFocus && !box.current?.contains(event.relatedTarget)) close()
  }

  const expanded = open && q !== ''
  return <div className={`global-search ${compact ? 'compact' : ''} ${size === 'large' ? 'is-large' : ''}`} ref={box} onBlur={onBlur}
    onKeyDown={(event) => { if (event.key === 'Escape' && open) { close(); input.current?.focus() } }}>
    <label className="sr-only" htmlFor={`${listId}-input`}>Search instruments</label>
    <div className="search-field"><Search size={15} aria-hidden="true" />
      <input ref={input} id={`${listId}-input`} type="search" role="combobox" aria-expanded={expanded} aria-controls={expanded ? listId : undefined} aria-autocomplete="list" aria-keyshortcuts="/"
        aria-activedescendant={expanded && items[active] ? `${listId}-${active}` : undefined} value={query} placeholder={placeholder} autoFocus={autoFocus} autoComplete="off" maxLength={64}
        onChange={(event) => { setQuery(event.target.value); setEarlyEnter(null); setOpen(true) }} onFocus={() => setOpen(true)} onKeyDown={onKeyDown} />
      {pending ? <Loader2 size={14} className="spinning" aria-hidden="true" /> : size === 'large' && query === '' && <kbd className="search-hint" aria-hidden="true">/</kbd>}
    </div>
    {/* mousedown keeps the focus in the field, so a click on a row is not lost when the list closes on blur */}
    {expanded && <div className="search-results" onMouseDown={(event) => event.preventDefault()}>
      <p className={shown.length || error !== null ? 'sr-only' : 'search-state'} role="status">{pending ? 'Searching…' : error !== null || !results ? '' : results.masterEmpty ? 'The instrument master is empty. Run the listing sync on the server.'
        : items.length === 0 ? `No instruments match “${q}”.` : `${items.length}${results.next ? ' or more' : ''} ${items.length === 1 && !results.next ? 'result' : 'results'}`}</p>
      {error !== null && <p className="search-state error" role="alert">{error}</p>}
      {error !== null && <button type="button" className="search-more" onClick={() => { setAttempt((n) => n + 1); input.current?.focus() }}>Try again</button>}
      {results && !pending && !results.masterEmpty && items.length === 0 && <div className="search-suggestions"><span>Try a symbol:</span>
        {SUGGESTIONS.map((term) => <button type="button" className="chip-button" key={term} aria-label={`Try ${term}`} onClick={() => { setQuery(term); input.current?.focus() }}>{term}</button>)}</div>}
      <div id={listId} role="listbox" aria-label="Instruments" aria-hidden={stale || undefined} className={stale ? 'is-stale' : undefined}>
        {shown.map((item, index) => {
          const availability = item.availability ? AVAILABILITY[item.availability] : undefined
          return <button type="button" role="option" tabIndex={-1} disabled={stale} id={`${listId}-${index}`} aria-selected={!stale && index === active} key={item.instrument_id}
            className={`search-option ${!stale && index === active ? 'active' : ''}`} onMouseMove={(event) => { if (event.movementX || event.movementY) setActive(index) }} onClick={() => choose(item)}>
            <span className="search-name"><span><Matched text={item.name} query={results!.query} /></span>{item.recommended && <Badge tone="info">Recommended</Badge>}</span>
            <span className="search-meta"><Matched text={describeInstrument(item)} query={results!.query} /></span>
            <span className="search-tags"><span className={`class-badge class-${item.asset_class}`}>{ASSET_CLASS_LABEL[item.asset_class] ?? item.asset_class}</span>
              {availability && <Badge tone={availability[0]} title={availability[2]}>{availability[1]}</Badge>}</span>
          </button>
        })}
      </div>
      {results?.next && !pending && <>
        {moreStatus === 'error' && <p className="search-state error" role="alert">More results could not be loaded.</p>}
        <button type="button" ref={moreButton} className="search-more" onClick={() => void loadMore()} aria-disabled={moreStatus === 'loading'}>{moreStatus === 'loading' ? 'Loading…' : moreStatus === 'error' ? 'Try again' : 'Load more results'}</button>
      </>}
    </div>}
  </div>
}
