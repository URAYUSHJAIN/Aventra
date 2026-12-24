import { ArrowRight, ChevronRight, Search } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent, type MouseEvent } from 'react'
import { CompanyCard } from '../components/company/CompanyCard'
import { CompanySource, StaleNotice } from '../components/company/CompanySource'
import { companyHref, countryName, displayName, statusText } from '../components/company/companyText'
import { FamilyExplorer } from '../components/company/FamilyExplorer'
import { Badge } from '../components/common/Badge'
import { Button } from '../components/common/Button'
import { EmptyState, ErrorState, LoadingState } from '../components/intelligence/StateViews'
import { useApiResource } from '../hooks/useApiResource'
import { ApiError } from '../services/apiClient'
import { getCompanyFamily, getCompanyOfInstrument, searchCompanies } from '../services/companyApi'
import type { CompanySummary } from '../types/api'

interface Crumb { lei: string; name: string }
interface View { lei: string | null; q: string; instrument: string | null; trail: Crumb[] }
const EXAMPLES = ['Reliance Industries', 'Tata Motors', 'Apple Inc.']
const MIN_QUERY = 2
const WAIT_HINT = 'The first visit to a company asks the public register several times. Later visits are faster.'

const readView = (): View => {
  const query = new URLSearchParams(window.location.search)
  const trail = (window.history.state as { trail?: Crumb[] } | null)?.trail
  return { lei: query.get('lei')?.trim().toUpperCase() || null, q: query.get('q')?.trim() ?? '', instrument: query.get('instrument')?.trim() || null, trail: Array.isArray(trail) ? trail : [] }
}
const plainClick = (event: MouseEvent) => !(event.metaKey || event.ctrlKey || event.shiftKey)

function SearchForm({ initial, onSearch }: { initial: string; onSearch: (q: string) => void }) {
  const [text, setText] = useState(initial)
  useEffect(() => setText(initial), [initial])      // Back and Forward change the search
  const submit = (event: FormEvent) => { event.preventDefault(); if (text.trim().length >= MIN_QUERY) onSearch(text.trim()) }
  return <form className="company-search" role="search" onSubmit={submit}>
    <label className="search-field"><Search size={18} aria-hidden="true" /><span className="sr-only">Company name, ISIN or LEI</span><input type="search" value={text} maxLength={100} placeholder="Company name, ISIN or LEI" onChange={(event) => setText(event.target.value)} /></label>
    <Button type="submit" disabled={text.trim().length < MIN_QUERY}>Search</Button>
  </form>
}

function Results({ q, onOpen }: { q: string; onOpen: (company: CompanySummary) => void }) {
  const { state, reload } = useApiResource((signal) => searchCompanies(q, signal), [q])
  if (state.status === 'error') return <ErrorState message={state.error} onRetry={reload} />
  if (state.status === 'loading') return state.retrying ? <ErrorState message={state.retrying.error} onRetry={reload} retrying /> : <LoadingState message="Searching the company register…" hint={null} />
  const { items, total, source } = state.data
  return <section aria-labelledby="results-title">
    <h2 id="results-title" className="company-results-title">{items.length === 0 ? `No company found for “${q}”` : `Companies for “${q}”`}</h2>
    <StaleNotice source={source} />
    {items.length === 0 ? <EmptyState message="Try the full legal name, for example “Reliance Industries Limited”. Companies without an LEI are not in this register." />
      : <><p className="note">{total > items.length ? `${items.length} of ${total.toLocaleString()} names, the closest first. Type more of the name to narrow the list.` : 'The closest names first. Similar names can be different companies.'}</p>
        <ul className="company-results">{items.map((c) => <li key={c.lei}><a href={companyHref(c.lei)} onClick={(event) => { if (plainClick(event)) { event.preventDefault(); onOpen(c) } }}>
          <span><strong>{displayName(c)}</strong><small>{[c.city, countryName(c.country), c.status !== 'ACTIVE' && statusText(c)].filter(Boolean).join(' · ')}</small></span>
          <span className="company-results-tags">{c.exact && <Badge tone="info">Same name</Badge>}{c.instrument_id && <Badge tone="positive">Listed share</Badge>}</span><ArrowRight size={16} aria-hidden="true" /></a></li>)}</ul></>}
    <CompanySource source={source} />
  </section>
}

function Family({ lei, focus, onOpen, onName }: { lei: string; focus: boolean; onOpen: (company: CompanySummary, from: Crumb) => void; onName: (name: string) => void }) {
  const { state, reload } = useApiResource((signal) => getCompanyFamily(lei, signal), [lei])
  const heading = useRef<HTMLHeadingElement>(null)
  const name = state.status === 'success' ? displayName(state.data.company) : null
  useEffect(() => { if (name) { onName(name); if (focus) heading.current?.focus({ preventScroll: true }) } }, [name, focus, onName])
  if (state.status === 'error') return <ErrorState message={state.error} onRetry={state.cause instanceof ApiError && state.cause.kind === 'client' ? undefined : reload} />
  if (state.status === 'loading') return state.retrying ? <ErrorState message={state.retrying.error} onRetry={reload} retrying /> : <LoadingState message="Reading the company register…" hint={WAIT_HINT} />
  const open = (company: CompanySummary) => onOpen(company, { lei, name: displayName(state.data.company) })
  return <><StaleNotice source={state.data.source} /><CompanyCard family={state.data} headingRef={heading} onOpen={open} /><FamilyExplorer family={state.data} onOpen={open} /><CompanySource source={state.data.source} /></>
}

// Comes from a "Company family" link: finds the company of a share, then continues with its LEI.
function FromInstrument({ instrument, onFound }: { instrument: string; onFound: (lei: string) => void }) {
  const { state, reload } = useApiResource((signal) => getCompanyOfInstrument(instrument, signal), [instrument])
  const lei = state.status === 'success' ? state.data.lei : null
  useEffect(() => { if (lei) onFound(lei) }, [lei, onFound])
  if (state.status !== 'error') return <LoadingState message="Finding the company of this share…" hint={WAIT_HINT} />
  const missing = state.cause instanceof ApiError && state.cause.status === 404
  return missing ? <EmptyState message={`${state.error} You can search for its legal name above.`} /> : <ErrorState message={state.error} onRetry={reload} />
}

export function CompaniesPage() {
  const [view, setView] = useState(readView)
  const [moved, setMoved] = useState(false)      // after a click inside the page, focus goes to the new company's name
  const [name, setName] = useState<Crumb | null>(null)
  useEffect(() => { const onPop = () => { setMoved(true); setView(readView()) }; window.addEventListener('popstate', onPop); return () => window.removeEventListener('popstate', onPop) }, [])
  const go = useCallback((url: string, trail: Crumb[] = [], replace = false) => {
    window.history[replace ? 'replaceState' : 'pushState']({ trail }, '', url)
    setMoved(!replace); setView(readView())
    if (!replace) window.scrollTo({ top: 0, behavior: 'instant' })
  }, [])
  const { lei, q, instrument, trail } = view
  const open = useCallback((company: CompanySummary, from?: Crumb) => {
    const path = from ? [...trail, from] : []
    const at = path.findIndex((c) => c.lei === company.lei)      // going back up shortens the path
    go(companyHref(company.lei), at >= 0 ? path.slice(0, at) : path)
  }, [go, trail])
  const onName = useCallback((text: string) => { if (lei) { setName({ lei, name: text }); document.title = `${text} · Company family | Aventra` } }, [lei])
  useEffect(() => { document.title = 'Company Families | Aventra' }, [lei])      // the name follows when the company is loaded
  const onFound = useCallback((found: string) => go(companyHref(found), [], true), [go])
  const crumb = (href: string, text: string, path: Crumb[]) => <li key={href}><a href={href} onClick={(event) => { if (plainClick(event)) { event.preventDefault(); go(href, path) } }}>{text}</a><ChevronRight size={14} aria-hidden="true" /></li>

  return <main id="main" className="page page-companies"><div className="wrap">
    {!lei && <header className="page-intro"><p className="eyebrow">COMPANIES</p><h1 className="display-title">Who belongs to <em>whom.</em></h1>
      <p className="section-intro">Search a company to see its parent and its subsidiaries, each one open to explore. The data comes from the public register of legal entities (GLEIF).</p></header>}
    <SearchForm initial={q} onSearch={(text) => go(`/companies?${new URLSearchParams({ q: text })}`)} />
    {lei ? <>
      <nav className="company-crumbs" aria-label="Path"><ol>{crumb('/companies', 'Companies', [])}{trail.map((c, i) => crumb(companyHref(c.lei), c.name, trail.slice(0, i)))}<li aria-current="page">{name?.lei === lei ? name.name : lei}</li></ol></nav>
      <Family key={lei} lei={lei} focus={moved} onOpen={open} onName={onName} />
    </> : q ? <Results q={q} onOpen={(company) => open(company)} /> : instrument ? <FromInstrument instrument={instrument} onFound={onFound} />
      : <div className="company-start"><p>Examples</p>{EXAMPLES.map((example) => <button key={example} type="button" className="chip-button" onClick={() => go(`/companies?${new URLSearchParams({ q: example })}`)}>{example}</button>)}
        <p className="note">Not included: ownership percentages, revenue, profit, associates and joint ventures. Companies that do not report their parent are missing.</p></div>}
  </div></main>
}
