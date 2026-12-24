import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from './App'
import { CorrelationPanel } from './components/intelligence/CorrelationPanel'
import { EscalationPanel } from './components/intelligence/EscalationPanel'
import { EvidenceChain } from './components/intelligence/EvidenceChain'
import { FingerprintGlyph } from './components/intelligence/FingerprintGlyph'
import { fail, mockFetch, ok } from './test/fetchMock'
import fixture from './test/fixtures/intelligence-demo.json'
import exp04 from '../../experiments/results/EXP-04_controlled_anomalies.json'
import { readable } from './utils/verdict'
import type { Agreement, Assessment, EscalationView, FingerprintDimension, Intelligence } from './types/api'

const health = { status: 'ok', database: 'ok', database_backend: 'sqlite', instrument_master_size: 68612, finbert_model_files: 'present', synthetic_test_data: false, pipeline_version: '0.2.0', job_mode: 'inline' }

function routeSite(url: string) {
  if (url.includes('/api/health')) return ok(health)
  if (url.includes('/api/watchlists/default')) return ok({ name: 'default', items: [] })
  if (url.includes('/api/instruments/search')) return ok({ items: [], next_cursor: null, query: 'x', master_size: 10, master_status: 'ok' })
  return fail(404, 'not found')
}

// Pages are separate chunks: wait for the page's own heading, as a visitor does.
async function visit(path: string) {
  window.history.replaceState(null, '', path)
  const view = render(<App />)
  await screen.findByRole('heading', { level: 1 }, { timeout: 15_000 })
  return view
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState(null, '', '/') })

describe('site shell', () => {
  it('reports an unreachable API in the footer instead of a healthy status', async () => {
    mockFetch(() => 'network-error')
    await visit('/about')
    expect(await screen.findByText('API unreachable')).toBeTruthy()
  })

  it('shows the live API status and pipeline version from /api/health', async () => {
    mockFetch(routeSite)
    await visit('/about')
    expect(await screen.findByText(/API online · pipeline v0\.2\.0/)).toBeTruthy()
  })

  it.each([
    ['/about', /Financial data is abundant/, 'About | Aventra'],
    ['/research', /research-first approach/, 'Research & Methodology | Aventra'],
    ['/doc', /Documentation/, 'Documentation | Aventra'],
    ['/contact', /Get in/, 'Contact | Aventra'],
    ['/today', /Which assets are unusual/, 'Unusual Today | Aventra'],
    ['/replay', /What did Aventra say/, 'Event Replay | Aventra'],
    ['/alerts', /Unusual days/, 'Alerts | Aventra'],
    ['/companies', /Who belongs to/, 'Company Families | Aventra'],
    ['/patent', /What we applied for/, 'Patent Application | Aventra'],
    ['/nowhere', /outside our coverage/, 'Page not found | Aventra'],
  ])('routes %s to its page with its own title', async (path, heading, title) => {
    mockFetch(routeSite)
    await visit(path)
    expect(screen.getByRole('heading', { level: 1, name: heading })).toBeTruthy()
    expect(document.title).toBe(title)
  })

  it('opens and closes the mobile navigation with the keyboard', async () => {
    mockFetch(routeSite)
    await visit('/about')
    const toggle = screen.getByRole('button', { name: 'Open navigation' })
    fireEvent.click(toggle)
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    expect(document.getElementById('mobile-nav')?.hidden).toBe(false)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(document.getElementById('mobile-nav')?.hidden).toBe(true)
  })

  it('keeps Tab inside the open mobile navigation and returns focus when it closes', async () => {
    mockFetch(routeSite)
    await visit('/about')
    const toggle = screen.getByRole('button', { name: 'Open navigation' })
    fireEvent.click(toggle)
    const stops = document.getElementById('mobile-nav')!.querySelectorAll<HTMLElement>('a, button, input')
    expect(document.activeElement).toBe(stops[0])
    stops[stops.length - 1].focus()
    fireEvent.keyDown(document.activeElement!, { key: 'Tab' })
    expect(document.activeElement).toBe(toggle)
    fireEvent.keyDown(toggle, { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(stops[stops.length - 1])
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    expect(document.activeElement).toBe(toggle)
  })

  it('marks the current page in the navigation', async () => {
    mockFetch(routeSite)
    await visit('/research')
    const nav = screen.getByRole('navigation', { name: 'Main navigation' })
    expect(within(nav).getByRole('link', { name: 'Research' }).getAttribute('aria-current')).toBe('page')
  })
})

describe('home page', () => {
  it('renders the hero, real master size and explicit no-watchlist states without inventing data', async () => {
    mockFetch(routeSite)
    await visit('/')
    expect(screen.getByRole('heading', { level: 1, name: /Is today unusual for this asset/ })).toBeTruthy()
    expect(await screen.findByText('68,612')).toBeTruthy()
    expect(await screen.findByText(/NO WATCHLIST CONFIGURED/)).toBeTruthy()
    expect(await screen.findByText(/No watchlist is configured/)).toBeTruthy()
    expect(screen.getByText(/Illustrative/)).toBeTruthy()
  })

  it('fills the hero search with an example query instead of showing a value', async () => {
    const fetchMock = mockFetch(routeSite)
    await visit('/')
    const searches = () => fetchMock.mock.calls.filter(([url]) => String(url).includes('/api/instruments/search?q=BTC')).length
    fireEvent.click(screen.getByRole('button', { name: 'Search for BTC' }))
    await waitFor(() => expect(searches()).toBe(1))
    fireEvent.click(screen.getByRole('button', { name: 'Search for BTC' }))      // the same example works again
    await waitFor(() => expect(searches()).toBe(2))
  })
})

describe('about page', () => {
  it('shows the decorative summit as hidden from assistive technology, labelled illustrative, with an SVG fallback without WebGL', async () => {
    mockFetch(routeSite)
    await visit('/about')
    const scene = document.querySelector('.about-visual .scene-mountain')
    expect(scene?.getAttribute('aria-hidden')).toBe('true')
    expect(scene?.querySelector('svg.scene-fallback')).toBeTruthy()
    expect(screen.getByText(/Illustrative, not data/)).toBeTruthy()
  })
})

describe('research page', () => {
  it('shows the EXP-04 numbers stored in experiments/results', async () => {
    mockFetch(routeSite)
    await visit('/research')
    type Cell = { mean: number | null }
    const summary = exp04.summary as unknown as Record<string, { detectors: Record<string, { single_day: { pr_auc: Cell }; several_days: { recall: Cell } }> }>
    const names = ['statistical', 'isolation_forest', 'lof', 'lstm_ae', 'fingerprint', 'ensemble_default', 'ensemble_calibrated', 'two_channel']
    const show = (value: number | null) => (value === null ? 'n/a' : value.toFixed(3))
    const rows = within(screen.getByRole('table')).getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell').map((c) => c.textContent))
    expect(rows).toEqual(names.map((n) => (['single_day', 'several_days'] as const).flatMap((family) => ['crypto', 'forex', 'mutual_fund'].map((cls) => {
      const d = summary[cls].detectors[n]
      return show(family === 'single_day' ? d.single_day.pr_auc.mean : d.several_days.recall.mean)
    }))))
  })
})

describe('documentation page', () => {
  it('states the true status of each publication and links only to real engineering docs', async () => {
    mockFetch(routeSite)
    await visit('/doc')
    for (const text of ['PATENT APPLICATION', 'RESEARCH PAPER', 'REVIEW PAPER', 'Published, not granted', 'In progress, coming soon', 'To be published soon in the AICTE Journal of ATG']) expect(screen.getByText(text)).toBeTruthy()
    expect(screen.getByRole('link', { name: /See the claims/ }).getAttribute('href')).toBe('/patent')
    expect(screen.getAllByRole('link').some((a) => /\.pdf$/i.test(a.getAttribute('href') ?? ''))).toBe(false)
    const docLinks = screen.getAllByRole('link').map((a) => a.getAttribute('href') ?? '').filter((href) => href.includes('/docs/'))
    expect(docLinks.length).toBeGreaterThan(0)
    docLinks.forEach((href) => expect(href).toMatch(/^https:\/\/github\.com\/URAYUSHJAIN\/Aventra\/blob\/main\/docs\/\d\d_[A-Z_]+\.md$/))
  })
})

describe('patent page', () => {
  it('shows the application facts and never claims a grant', async () => {
    mockFetch(routeSite)
    await visit('/patent')
    const text = document.querySelector('main')!.textContent!
    for (const fact of ['202611136513', 'ABES Engineering College', '14 November 2026', '18 December 2026', 'Awaiting request for examination', 'Published, not granted', 'It is not a legal opinion']) expect(text).toContain(fact)
    expect(document.body.textContent).not.toMatch(/patented/i)
    expect(text.match(/granted/gi)?.length).toBe(text.match(/not granted/gi)?.length)
    expect(text).not.toMatch(/@/)
    expect(screen.getByRole('img', { name: /202611136513.*Awaiting Request for Examination/ })).toBeTruthy()
  })

  it('filters the claimed elements by status and links only to existing pages', async () => {
    mockFetch(routeSite)
    await visit('/patent')
    const elements = () => document.querySelectorAll('.claim-element').length
    const total = elements()
    const missing = document.querySelectorAll('.claim-element.is-not_implemented').length
    screen.getAllByRole('article').flatMap((card) => within(card).queryAllByRole('link')).forEach((a) => expect(a.getAttribute('href')).toMatch(/^\/(intelligence|alerts|behavioural-fingerprint|risk-evidence)(\?|$)/))
    const filter = screen.getByRole('button', { name: `Not implemented ${missing}` })
    fireEvent.click(filter)
    expect(filter.getAttribute('aria-pressed')).toBe('true')
    expect(elements()).toBe(missing)
    fireEvent.click(screen.getByRole('button', { name: /^All/ }))
    expect(elements()).toBe(total)
  })
})

describe('intelligence visuals', () => {
  const event = fixture.events[0] as unknown as Assessment

  it('groups the backend evidence items into the five chain stages', () => {
    render(<EvidenceChain assessment={event} />)
    const stages = screen.getAllByRole('listitem').filter((li) => li.classList.contains('chain-stage'))
    expect(stages.map((s) => s.querySelector('strong')?.textContent)).toEqual(['Signal', 'Context', 'Event / news', 'Interpretation', 'Risk'])
    const count = (type: string) => event.evidence.filter((e) => e.type === type).length
    expect(stages[0].querySelectorAll('.chain-node')).toHaveLength(count('price') + count('volume') + count('volatility'))
    expect(stages[2].querySelectorAll('.chain-node')).toHaveLength(count('news') + count('sentiment'))
    expect(stages[4].querySelectorAll('.chain-node')).toHaveLength(count('risk'))
  })

  it('says news context is unavailable rather than leaving the news stage blank', () => {
    const noNews = { ...event, evidence: event.evidence.filter((e) => e.type !== 'news' && e.type !== 'sentiment' && e.type !== 'correlation'), correlation: { ...event.correlation, status: 'news_unavailable', matches: [] } } as Assessment
    render(<EvidenceChain assessment={noNews} />)
    expect(screen.getByText('News context unavailable for this instrument.')).toBeTruthy()
  })

  // Shape of describe() in ml/temporal/escalation.py for an active build-up; TEST:DEMO itself has none.
  const buildUp: EscalationView = { level: 1.14, stage: 'alert', driver: 'price_down', driver_label: 'falling prices', signal_group: 'price', started: '2026-06-11', observations: 3, started_at: '2026-06-11T03:45:00Z',
    explanation: 'Build-up of falling prices over 3 observations since 2026-06-11; escalation level 1.14 (alert at 1.00).' }
  const demo = fixture as unknown as Intelligence

  it('shows the driver and start of a build-up in the escalation panel and in the context stage of the evidence chain', () => {
    const focus: Assessment = { ...event, escalation: buildUp, evidence: [{ timestamp: buildUp.started_at!, type: 'escalation', signal: 'temporal_escalation', description: buildUp.explanation, value: buildUp.level, source: 'aventra:temporal_escalation', gap_minutes_from_previous: null }, ...event.evidence] }
    const data: Intelligence = { ...demo, escalation: { ...demo.escalation!, alerts: [{ ...buildUp, date: '2026-06-15', until: '2026-06-16' }] } }
    render(<EscalationPanel data={data} focus={focus} />)
    expect(screen.getByText('Build-up alert')).toBeTruthy()
    expect(screen.getByText(buildUp.explanation)).toBeTruthy()
    expect(screen.getByText(/falling prices, building up since/)).toBeTruthy()
    cleanup()
    render(<EvidenceChain assessment={focus} />)
    expect(document.querySelector('.stage-context .node-escalation')?.textContent).toContain(readable(buildUp.explanation))      // dates in the page's format
  })

  it('says escalation is unavailable for short histories and for results stored before it existed', () => {
    render(<EscalationPanel data={{ ...demo, escalation: { ...demo.escalation!, status: 'insufficient_history', reason: 'too few rows', current: null, alerts: [], series: [] } }} focus={{ ...event, escalation: null }} />)
    expect(screen.getByText(/Escalation is unavailable: not enough history \(too few rows\)/)).toBeTruthy()
    cleanup()
    render(<EscalationPanel data={{ ...demo, escalation: undefined }} focus={{ ...event, escalation: undefined }} />)
    expect(screen.getByText(/computed before the escalation channel existed/)).toBeTruthy()
  })

  it.each([['supports', 'Supports'], ['contradicts', 'Contradicts'], ['neutral_news', 'Neutral'], ['mixed_news', 'Divided'], ['not_applicable', 'Not applicable'], ['unavailable', 'Unavailable']] as Array<[Agreement['state'], string]>)('labels the news/price direction check %s as %s', (state, text) => {
    const agreement: Agreement = { state, label: 'x', sentiment: null, articles_scored: 0, return: null, explanation: 'Explanation from the API.', interpretation: 'Compares directions only.' }
    render(<CorrelationPanel assessment={{ ...event, correlation: { ...event.correlation, agreement } }} />)
    expect(screen.getByText(text, { selector: '.corr-agreement .badge' })).toBeTruthy()
    expect(screen.getByText('Explanation from the API.')).toBeTruthy()
  })

  it('draws the fingerprint signature from the API robust z-scores with a text alternative', () => {
    const dimensions = fixture.fingerprint.dimensions as FingerprintDimension[]
    render(<FingerprintGlyph dimensions={dimensions} />)
    const glyph = screen.getByRole('img', { name: /Behavioural fingerprint signature/ })
    for (const d of dimensions) expect(glyph.getAttribute('aria-label')).toContain(d.label)
    expect(glyph.querySelectorAll('.fp-point')).toHaveLength(dimensions.filter((d) => d.robust_z !== null).length)
  })
})
