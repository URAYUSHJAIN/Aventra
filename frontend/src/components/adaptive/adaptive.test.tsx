import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { AlertsPage } from '../../pages/AlertsPage'
import { CapabilityPage } from '../../pages/CapabilityPage'
import { IntelligencePage } from '../../pages/IntelligencePage'
import { fail, mockFetch, ok } from '../../test/fetchMock'
import { ALERT_ONLY_DAY, adaptive, alert, attribution, capture, demoWithAdaptive, finishedCapture, orderbookInfo } from '../../test/fixtures/adaptive'
import { CLAIMS } from '../../data/patentClaims'
import type { Attribution, Intelligence, MarketAlert, OrderbookCapture, SentimentDynamics, VerdictState } from '../../types/api'
import { fmtDate } from '../../utils/format'
import { AdaptiveLimitPanel } from './AdaptiveLimitPanel'
import { AlertCard } from './AlertCard'
import { AttributionPanel } from './AttributionPanel'
import { BehaviourMap } from './BehaviourMap'
import { DayCursorProvider } from './DayCursor'
import { OrderBookPanel } from './OrderBookPanel'
import { buildReport } from './ReportActions'
import { SentimentPulse } from './SentimentPulse'
import { VerdictBar } from './VerdictBar'

const LATEST = '2026-12-23'
const reduceMotion = (matches: boolean) => vi.stubGlobal('matchMedia', () => ({ matches, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
const open = async (data: Intelligence, query = '') => {
  window.history.replaceState(null, '', `/intelligence?id=TEST:DEMO${query}`)
  mockFetch((url) => (url.includes('/api/intelligence/') ? ok(data) : fail(404, 'not found')))
  render(<IntelligencePage />)
  await screen.findByRole('heading', { name: /Price with detected anomalies/ })
}

afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); window.history.replaceState(null, '', '/') })

describe('verdict and day picker', () => {
  it('opens on the latest day, not on the last flagged day', async () => {
    const data = demoWithAdaptive()
    await open(data)
    const latest = data.current_assessment.trading_date
    expect(screen.getByRole('button', { name: new RegExp(`^Latest · ${fmtDate(latest)}`) }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByText(adaptive.verdict.headline)).toBeTruthy()
    for (const name of [/Is the score high for this asset/, /What drove the score/, /Signals aligned with/, /Risk signal/]) expect(screen.getByRole('heading', { name }).textContent).toContain(fmtDate(latest))
    expect(screen.getByRole('heading', { name: /What the evidence shows/ })).toBeTruthy()      // a quiet day was not "flagged"
  })

  it('moves every affected panel to a chosen day and back', async () => {
    const data = demoWithAdaptive(), event = data.events[0]
    await open(data)
    const picker = screen.getByRole('group', { name: 'Day shown in the panels' })
    fireEvent.click(within(picker).getByRole('button', { name: new RegExp(fmtDate(event.trading_date)) }))
    expect(screen.getByRole('heading', { name: /Why this was flagged/ }).textContent).toContain(fmtDate(event.trading_date))
    expect(new URLSearchParams(window.location.search).get('day')).toBe(event.trading_date)
    fireEvent.click(within(picker).getByRole('button', { name: /^Latest/ }))
    expect(screen.queryByRole('heading', { name: /Why this was flagged/ })).toBeNull()
    expect(new URLSearchParams(window.location.search).get('day')).toBeNull()
  })

  it('shows the alert card and says what was not computed on an alert day without an event', async () => {
    await open(demoWithAdaptive(), `&day=${ALERT_ONLY_DAY}`)
    expect(screen.getByRole('article', { name: 'Why this day raised an alert' }).textContent).toContain('Above the adaptive limit')
    const line = screen.getAllByText(/not computed for this day/)      // one line for all three, and links to any of them still arrive there
    expect(line).toHaveLength(1)
    expect(line[0].textContent).toMatch(/^Correlation, risk details and evidence are/)
    for (const id of ['correlation', 'risk', 'evidence']) expect(document.getElementById(id)?.closest('.fold-none')).toBeTruthy()
    expect(screen.queryByText('Statistical z-score')).toBeNull()
  })

  it('falls back to the latest day when the requested day is not in the result', async () => {
    await open(demoWithAdaptive(), '&day=2020-01-01')
    expect(screen.getByText(/is not an alert day in this result/)).toBeTruthy()
    expect(screen.getByRole('button', { name: /^Latest/ }).getAttribute('aria-pressed')).toBe('true')
  })

  it('works with results stored before the adaptive layer and offers a re-run', async () => {
    const data = demoWithAdaptive()
    delete data.adaptive; delete data.current_assessment.attribution
    await open(data)
    expect(document.querySelector('.verdict-headline')?.textContent).toMatch(/^No unusual score for /)
    expect(document.querySelector('.verdict-reason')?.textContent).toContain('own limit is not available: this result was stored before it existed.')
    // The stored sentence ("showed behaviour that deviated from its own historical baseline") read like an alert on a day that raised none.
    expect(document.querySelector('.panel-evidence .adaptive-lead')?.textContent).toMatch(/^Some signals were outside their usual range on .*, but not enough to raise an alert\.$/)
    expect(screen.getAllByText(/stored before this feature existed/)).toHaveLength(3)
    expect(screen.getAllByRole('button', { name: /Re-run analysis/ }).length).toBeGreaterThan(1)
  })

  it('never shows an unscored latest day as 0.00 or LOW', async () => {
    const data = demoWithAdaptive((b) => ({ ...b, verdict: { state: 'not_scored', headline: 'The latest day could not be scored.', detail: 'Volume is missing.', tone: 'neutral' }, current: { ...b.current, score: null, score_status: 'not_scored' } }))
    data.current_assessment.anomaly.score_status = 'not_scored'
    data.current_assessment.anomaly.anomaly_score = 0
    await open(data)
    const metrics = document.querySelector('.ws-state') as HTMLElement
    expect(within(metrics).getByText('Not scored')).toBeTruthy()
    expect(within(metrics).queryByText(/LOW/)).toBeNull()
    expect(screen.getByRole('heading', { name: /Risk signal/ }).closest('section')?.textContent).not.toContain('LOW')
  })

  it('says how high the score can go without news', async () => {
    const data = demoWithAdaptive()
    Object.assign(data.current_assessment.risk, { max_reachable: 55, max_reachable_level: 'ELEVATED', max_reachable_reason: 'no_news_context' })
    await open(data)
    expect(screen.getAllByText(/Without news the highest possible score is 55/).length).toBe(2)
  })

  it('names the state in words as well as colour', () => {
    render(<VerdictBar data={demoWithAdaptive()} />)
    const bar = screen.getByRole('region', { name: 'Verdict for the latest day' })
    expect(bar.className).toContain('tone-warning')
    expect(bar.textContent).toContain('Turbulent, asset within its range')
    expect(bar.textContent).toContain('Additional signal · not validated')
  })
})

describe('verdict states and alert card', () => {
  it.each([['flagged_fixed_only', 'Above the fixed limit only'], ['escalation_alert', 'Unusual behaviour built up over several days']] as Array<[VerdictState, string]>)('names the state %s', (state, text) => {
    render(<VerdictBar data={demoWithAdaptive((b) => ({ ...b, verdict: { ...b.verdict, state, tone: 'elevated' } }))} />)
    const bar = screen.getByRole('region', { name: 'Verdict for the latest day' })
    expect(bar.className).toContain('tone-elevated')
    expect(bar.textContent).toContain(text)
  })

  it('places the alert day itself on the map', () => {
    render(<AlertCard alert={alert} />)
    expect(screen.getByText(/the alert day is outside the normal region/, { selector: 'p' })).toBeTruthy()
  })

  it.each([
    ['has no point', { path: [alert.path[0], { date: alert.trading_date, x: null, y: null, outside: null }] }],
    ['is missing from the path', { path: [alert.path[0]] }],
  ] as Array<[string, Partial<MarketAlert>]>)('does not use the day before when the alert day %s', (_case, over) => {
    render(<AlertCard alert={{ ...alert, ...over }} />)
    expect(screen.getByText('This day could not be placed on the map.')).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/the alert day is/i)
    expect(screen.queryByRole('img', { name: /alert day/ })).toBeNull()
  })

  it('marks a withdrawn alert and does not call it new', () => {
    render(<AlertCard alert={{ ...alert, withdrawn: true }} fresh />)
    expect(screen.getByText('Withdrawn by a later analysis')).toBeTruthy()
    expect(screen.getByRole('article').className).toContain('is-withdrawn')
    expect(screen.queryByText('new')).toBeNull()
  })

  it('does not claim that the macro index changes the tolerance', () => {
    const row = CLAIMS.flatMap((c) => c.elements).find((e) => e.element === 'Macroeconomic volatility index')
    expect(row).toMatchObject({ status: 'not_implemented', note: 'Shown as context only; it does not change the tolerance.' })
  })
})

describe('adaptive limit, attribution and map', () => {
  const renderBoth = (block = adaptive, date = LATEST) => render(<DayCursorProvider day={date}><AdaptiveLimitPanel adaptive={block} date={date} latestDate={LATEST} /><BehaviourMap adaptive={block} date={date} latestDate={LATEST} /></DayCursorProvider>)

  it('shows the counts, the limits and the context-only macro index', () => {
    renderBoth()
    expect(document.querySelector('.limit-counts')?.textContent).toContain('fixed 3 · adaptive 3 · only adaptive 0')
    expect(screen.getByText(/does not change the limit/)).toBeTruthy()
    expect(screen.getByText(/Its settings are provisional/)).toBeTruthy()
  })

  it.each([
    [0.35, 0.15, /at its minimum of 0.35. The minimum decided it/], [0.9, 0.15, /at its maximum of 0.90. The maximum decided it/],
    [0.41, 0.15, /market state multiplies the limit by 1.15/], [0.41, 0, /market state does not change the limit/], [null, 0.15, /no adaptive limit for the latest day/],
  ] as Array<[number | null, number, RegExp]>)('says what decided a limit of %s with gain %s', (limit, gain, text) => {
    renderBoth({ ...adaptive, current: { ...adaptive.current, limit }, limit_method: { ...adaptive.limit_method, regime_gain: gain } })
    const note = screen.getByText(/Today’s volatility over 20 days/)
    expect(note.textContent).toMatch(text)
    if (limit !== 0.41 || gain === 0) expect(note.textContent).not.toContain('multiplies')
  })

  it('counts only the metrics that were evaluated', () => {
    const [first, second, vae] = adaptive.deviations.metrics
    const off = { value: null, percentile: null, limit: null }
    renderBoth({ ...adaptive, deviations: { ...adaptive.deviations, metrics: [first, second, { ...vae, ...off, status: 'insufficient_history' }] } })
    expect(screen.getByText(/^0 of 2 evaluated metrics beyond their limits/)).toBeTruthy()
    cleanup()
    renderBoth({ ...adaptive, deviations: { ...adaptive.deviations, metrics: [first, second, vae].map((m) => ({ ...m, ...off, status: 'not_scored' as const })) } })
    expect(screen.getByText('No metric could be evaluated for this day.')).toBeTruthy()
  })

  it('tells screen readers the day after a pause or a step, not on every replay frame', () => {
    vi.useFakeTimers()
    renderBoth()
    const live = document.querySelector('.replay [aria-live="polite"]') as HTMLElement
    expect(document.querySelector('.replay output')?.getAttribute('aria-live')).toBe('off')
    fireEvent.click(screen.getByRole('button', { name: 'Play replay' }))
    act(() => { vi.advanceTimersByTime(300) })      // one step at normal speed (280 ms)
    expect(live.textContent).toBe('')
    fireEvent.click(screen.getByRole('button', { name: 'Pause replay' }))
    expect(live.textContent).toContain(fmtDate('2026-12-04'))
    fireEvent.click(screen.getByRole('button', { name: 'Previous day' }))
    expect(live.textContent).toContain(fmtDate('2026-12-03'))
    fireEvent.click(screen.getByRole('button', { name: 'Play replay' }))
    act(() => { vi.advanceTimersByTime(2_000) })
    expect(live.textContent).toContain(fmtDate(LATEST))
  })

  it('moves the score chart and the map together from the keyboard', () => {
    renderBoth()
    const chart = screen.getByRole('slider', { name: 'Day in the score chart' })
    fireEvent.keyDown(chart, { key: 'ArrowLeft' })
    expect(chart.getAttribute('aria-valuetext')).toContain('could not be scored')
    expect(screen.getByText(/no map position/, { selector: '.adaptive-lead' })).toBeTruthy()
    fireEvent.keyDown(chart, { key: 'ArrowLeft' })
    expect(screen.getByRole('img', { name: /Behaviour map/ }).getAttribute('aria-label')).toContain('outside the normal region')
    fireEvent.click(screen.getByRole('button', { name: 'Previous day' }))
    expect(chart.getAttribute('aria-valuetext')).toContain(fmtDate('2026-12-03'))
    fireEvent.change(screen.getByRole('slider', { name: 'Replay day' }), { target: { value: '3' } })
    expect(chart.getAttribute('aria-valuetext')).toContain(fmtDate(LATEST))
  })

  it('replays from the first day and stops at the last one', () => {
    vi.useFakeTimers()
    renderBoth()
    fireEvent.click(screen.getByRole('button', { name: 'Play replay' }))
    const chart = screen.getByRole('slider', { name: 'Day in the score chart' })
    expect(chart.getAttribute('aria-valuenow')).toBe('1')
    act(() => { vi.advanceTimersByTime(2_000) })
    expect(chart.getAttribute('aria-valuenow')).toBe('4')
    expect(screen.getByRole('button', { name: 'Play replay' })).toBeTruthy()
  })

  it('keeps Play under reduced motion, because the reader starts it: one day every 600 ms and no speed choice', () => {
    vi.useFakeTimers()
    reduceMotion(true)
    renderBoth()
    fireEvent.click(screen.getByRole('button', { name: 'Play replay' }))
    act(() => { vi.advanceTimersByTime(599) })
    expect((screen.getByRole('slider', { name: 'Replay day' }) as HTMLInputElement).value).toBe('0')
    act(() => { vi.advanceTimersByTime(1) })
    expect((screen.getByRole('slider', { name: 'Replay day' }) as HTMLInputElement).value).toBe('1')
    expect(screen.queryByRole('button', { name: /speed/ })).toBeNull()
    expect(screen.getByRole('slider', { name: 'Replay day' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Previous day' })).toBeTruthy()
  })

  it('warns when the map hides most of the deviation, and lists flat dimensions', () => {
    renderBoth({ ...adaptive, trajectory: { ...adaptive.trajectory, plane_share: 0.31 }, deviations: { ...adaptive.deviations, excluded_dimensions: ['range_pct'] } })
    expect(screen.getByText(/shows only 31% of the latest day/)).toBeTruthy()
    expect(screen.getByText(/almost flat: range pct/)).toBeTruthy()
  })

  it('gives metric values and limits for the latest day and percentiles only for other days', () => {
    renderBoth()
    expect(screen.getAllByText('within its limit')).toHaveLength(3)
    cleanup()
    renderBoth(adaptive, '2026-12-04')
    expect(screen.queryByText('within its limit')).toBeNull()
    expect(screen.getByText(/Values and limits are given for the latest day only/)).toBeTruthy()
  })

  it('keeps the other metrics when one failed', () => {
    const [first, second, vae] = adaptive.deviations.metrics
    renderBoth({ ...adaptive, deviations: { ...adaptive.deviations, vae_model: null, metrics: [first, second, { ...vae, status: 'disabled', value: null, percentile: null, limit: null }] } })
    expect(screen.getByText('Switched off on this server.')).toBeTruthy()
    expect(screen.getAllByText('within its limit')).toHaveLength(2)
  })

  it.each([['insufficient_history', /not enough earlier days/], ['failed', /the calculation failed/]] as const)('explains the state %s', (status, text) => {
    const off = { status, reason: status === 'failed' ? 'internal_error' : 'Only 80 earlier scores.', version: 'adaptive-v1', validated: false, notice: '' }
    render(<DayCursorProvider day={LATEST}><AdaptiveLimitPanel adaptive={off} date={LATEST} latestDate={LATEST} /></DayCursorProvider>)
    expect(screen.getByRole('status').textContent).toMatch(text)
    expect(screen.queryByText(/internal_error/)).toBeNull()
  })

  it('shows the percentages exactly as sent, and the sum', () => {
    render(<AttributionPanel attribution={attribution} date={LATEST} />)
    const rows = within(screen.getByRole('list', { name: 'Contribution of each behaviour' })).getAllByRole('listitem')
    expect(rows.map((r) => r.querySelector('strong')?.textContent)).toEqual(['34.5%', '32.2%', '13.6%', '11.5%', '8.0%', '0.2%'])
    expect(document.querySelector('.contrib-sum')?.textContent).toBe('0.70 = 0.00 base + 0.70 contributions')
  })

  it.each(['nothing_to_attribute', 'not_scored', 'failed'] as Array<Attribution['status']>)('gives a reason instead of bars for %s', (status) => {
    render(<AttributionPanel attribution={{ ...attribution, status, contributions: [], reason: 'A reason from the API.' }} date={LATEST} />)
    expect(screen.getByText('A reason from the API.')).toBeTruthy()
    expect(screen.queryByRole('list')).toBeNull()
  })

  it('adds the new panels to the capability pages', async () => {
    window.history.replaceState(null, '', '/anomaly-detection?id=TEST:DEMO')
    mockFetch(() => ok(demoWithAdaptive()))
    render(<CapabilityPage capability="anomaly" />)
    expect(await screen.findByRole('heading', { name: /Is the score high for this asset/ })).toBeTruthy()
    expect(screen.getByRole('heading', { name: /What drove the score/ })).toBeTruthy()
    cleanup()
    render(<CapabilityPage capability="fingerprint" />)
    expect(await screen.findByRole('heading', { name: /Where the asset is, compared with its normal/ })).toBeTruthy()
  })
})

describe('news tone', () => {
  it('shows unknown conditions as unknown and does not call the checklist a detection', () => {
    render(<SentimentPulse sentiment={adaptive.sentiment} />)
    expect(screen.getByRole('heading', { name: /checklist: 1 of 4 met/ })).toBeTruthy()
    expect(screen.getByText('Volume of 2 or more robust z').closest('li')?.textContent).toContain('unknown')
    expect(screen.getByText(/not a detection/)).toBeTruthy()
  })

  it.each([['unavailable', 'No permitted news source.'], ['no_relevant_news', null], ['insufficient_history', null], ['not_available', 'Not built.']] as Array<[SentimentDynamics['status'], string | null]>)('explains the state %s', (status, reason) => {
    render(<SentimentPulse sentiment={{ status, reason }} />)
    expect(screen.getByRole('status').textContent).toBeTruthy()
    if (reason) expect(screen.getByRole('status').textContent).toContain(reason)
  })

  it('tells a day that was not searched from a day without articles', () => {
    const at = (n: number) => `2026-12-${n}T18:00:00Z`
    render(<SentimentPulse sentiment={{ ...adaptive.sentiment, series: [{ at: at(20), polarity: null, articles: null }, { at: at(21), polarity: 0.1, articles: null }, { at: at(22), polarity: null, articles: 0 }, { at: at(23), polarity: 0.21, articles: 19 }] }} />)
    const titles = [...document.querySelectorAll('.polarity span[title]')].map((s) => s.getAttribute('title')!.split(': ').pop())
    expect(titles).toEqual(['not searched', '+0.10, day not fully searched', 'no articles', '+0.21, 19 articles'])
    expect(screen.getByRole('img', { name: /News tone by day/ }).getAttribute('aria-label')).not.toContain('null')
    expect(screen.getByText(/striped: not searched/)).toBeTruthy()
  })

  it('labels GDELT times as crawl times, links the source and refuses unsafe links', () => {
    const sentiment: SentimentDynamics = { ...adaptive.sentiment, source: 'gdelt_gal', attribution: { text: 'Source: The GDELT Project', url: 'https://www.gdeltproject.org' }, coverage: { from: '2026-12-22T00:00:00Z', to: '2026-12-23T00:00:00Z' },
      articles: [{ headline: 'Ether falls', url: 'https://example.com/a', source: 'example.com', seen_at: '2026-12-22T10:00:00Z', sentiment: null }, { headline: 'Bad link', url: 'javascript:alert(1)', source: null, seen_at: '2026-12-22T11:00:00Z', sentiment: -0.4 }] }
    render(<SentimentPulse sentiment={sentiment} />)
    expect(screen.getAllByText(/seen by GDELT/, { selector: '.news-meta span' })).toHaveLength(2)
    expect(screen.getByRole('link', { name: 'Source: The GDELT Project' }).getAttribute('href')).toBe('https://www.gdeltproject.org')
    expect(screen.queryByRole('link', { name: 'Bad link' })).toBeNull()
    expect(screen.getByText(/not part of the correlation or risk result/)).toBeTruthy()
    cleanup()
    render(<SentimentPulse sentiment={{ ...sentiment, attribution: 'Data from GDELT' }} />)
    expect(screen.getByText(/Data from GDELT/)).toBeTruthy()
  })
})

describe('order book', () => {
  const ID = 'CRYPTO:ETH-USDT'

  it('captures, polls until finished and tags measured and estimated figures', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let polls = 0
    const fetchMock = mockFetch((url, init) => (init?.method === 'POST' ? { status: 202, body: { success: true, data: capture } } : url.includes('/captures/') ? ok(++polls < 2 ? capture : finishedCapture) : ok(orderbookInfo)))
    render(<OrderBookPanel instrumentId={ID} />)
    fireEvent.click(await screen.findByRole('button', { name: /Start 30-second capture/ }))
    expect(await screen.findByText('Capturing')).toBeTruthy()
    expect(screen.getByText(/^Patterns like these also come from ordinary market making.*Common on busy markets/)).toBeTruthy()
    await act(async () => { await vi.advanceTimersByTimeAsync(2_500) })
    expect(await screen.findByText('Finished')).toBeTruthy()
    expect(screen.getByText(/^Cancelled per traded/).textContent).toContain('estimate')
    expect(screen.getByText(/^Median spread/).textContent).toContain('measured')
    const calls = fetchMock.mock.calls.length
    await act(async () => { await vi.advanceTimersByTimeAsync(5_000) })
    expect(fetchMock.mock.calls.length).toBe(calls)      // no polling after the end
  })

  it('counts down the cooldown the server asks for', async () => {
    mockFetch((_url, init) => (init?.method === 'POST' ? { status: 429, body: { success: false, error: 'Wait before the next capture.', code: 'CAPTURE_COOLDOWN', retry_after: 18 } } : ok(orderbookInfo)))
    render(<OrderBookPanel instrumentId={ID} />)
    fireEvent.click(await screen.findByRole('button', { name: /Start 30-second capture/ }))
    expect((await screen.findByRole('alert')).textContent).toContain('Wait before the next capture.')
    expect((screen.getByRole('button', { name: /Ready in 18 s/ }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('says why an instrument has no order book, and reports a failed request', async () => {
    mockFetch(() => ok({ ...orderbookInfo, supported: false, reason: 'No permitted order-book feed for this pair.', venue: null, symbol: null, mode: null }))
    render(<OrderBookPanel instrumentId={ID} />)
    expect(await screen.findByText('No permitted order-book feed for this pair.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /capture/ })).toBeNull()
    cleanup()
    mockFetch(() => fail(500, 'Unexpected error.'))
    render(<OrderBookPanel instrumentId={ID} />)
    expect((await screen.findByRole('alert', {}, { timeout: 4_000 })).textContent).toContain('Unexpected error.')
  })

  it('shows a seen pattern in a neutral tone with its count', async () => {
    const seen = { ...finishedCapture.indicators[0], state: 'pattern_seen' as const, count: 11, detail: '11 large quotes were withdrawn.' }
    mockFetch(() => ok({ ...orderbookInfo, last_capture: { ...finishedCapture, indicators: [seen] } }))
    render(<OrderBookPanel instrumentId={ID} />)
    expect((await screen.findByText('Pattern seen · 11')).className).toContain('tone-neutral')
  })

  it('names what sampled snapshots cannot measure instead of showing 0', async () => {
    const none = { bid: null, ask: null }
    const sampled: OrderbookCapture = { ...finishedCapture, mode: 'sampled_snapshots', latest: { ...capture.latest!, imbalance: null }, series: [{ ...capture.series[0], updates: null, quote_volatility_bps: null, imbalance: null, added: none, removed: none, traded: none }],
      summary: { ...finishedCapture.summary!, updates_per_second: null, quote_volatility_bps: null, traded_notional: null, removed_notional: null, cancelled_notional_estimate: null, cancel_to_fill_estimate: null, cancel_share_estimate: null } }
    mockFetch(() => ok({ ...orderbookInfo, mode: 'sampled_snapshots', last_capture: sampled }))
    render(<OrderBookPanel instrumentId={ID} />)
    expect(await screen.findAllByText('not measured in this mode')).toHaveLength(8)
    expect(screen.queryByText('0', { selector: 'strong' })).toBeNull()
  })

  it('shows a partial capture with its reason and the snapshot mode', async () => {
    mockFetch(() => ok({ ...orderbookInfo, mode: 'sampled_snapshots', last_capture: { ...finishedCapture, status: 'partial', mode: 'sampled_snapshots', gap_check: 'gap', reason: 'A message gap ended the capture.' } }))
    render(<OrderBookPanel instrumentId={ID} />)
    expect(await screen.findByText('Stopped early')).toBeTruthy()
    expect(screen.getByText('A message gap ended the capture.')).toBeTruthy()
    expect(screen.getByText(/sampled snapshots, not a stream/)).toBeTruthy()
  })
})

class FakeEventSource extends EventTarget {
  static CLOSED = 2
  static last: FakeEventSource | null = null
  static opened = 0
  readyState = 1
  onerror: (() => void) | null = null
  constructor(readonly url: string) { super(); FakeEventSource.last = this; FakeEventSource.opened++ }
  close() { this.readyState = 2 }
  send(type: string, data: unknown) { act(() => { this.dispatchEvent(new MessageEvent(type, { data: JSON.stringify(data) })) }) }
  fail(readyState: number) { this.readyState = readyState; act(() => this.onerror?.()) }
}

describe('alerts page', () => {
  beforeEach(() => { FakeEventSource.last = null; FakeEventSource.opened = 0; vi.stubGlobal('EventSource', FakeEventSource) })
  const list = (alerts = [alert]) => ok({ alerts, latest_event_id: null })

  it('lists stored alerts, goes live and announces a new one once', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    mockFetch(() => list())
    render(<AlertsPage />)
    expect(await screen.findByRole('heading', { name: /Ethereum \/ USD/ })).toBeTruthy()
    expect(screen.getByRole('link', { name: /Open this day/ }).getAttribute('href')).toBe('/intelligence?id=CRYPTO%3ACB-ETH-USD&day=2026-12-04')
    FakeEventSource.last!.send('hello', { poll_seconds: 5 })
    expect(screen.getByText('Live')).toBeTruthy()
    expect(screen.queryByText('new')).toBeNull()
    const next = { ...alert, alert_id: 'AL-NEW', name: 'Bitcoin / USD', trading_date: '2026-12-23', first_seen_at: '2026-12-23T19:00:00Z' }
    FakeEventSource.last!.send('alert', next)
    FakeEventSource.last!.send('alert', next)
    expect(screen.getByText(/^New alert: Bitcoin \/ USD/)).toBeTruthy()
    expect([...document.querySelectorAll('.alert-row h3 button > span')].map((name) => name.textContent)).toEqual(['Bitcoin / USD', 'Ethereum / USD'])      // newest day first
    FakeEventSource.last!.send('bye', { reason: 'rotate' })
    expect(screen.getByText('Live')).toBeTruthy()      // the server ends every stream after two minutes: a short gap is not reported
    await act(async () => { await vi.advanceTimersByTimeAsync(2_100) })
    expect(FakeEventSource.opened).toBe(2)
    expect(screen.getByText('Reconnecting')).toBeTruthy()
    FakeEventSource.last!.send('hello', { poll_seconds: 5 })
    expect(screen.getByText('Live')).toBeTruthy()
  })

  it('checks every 30 seconds when the stream is refused', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fetchMock = mockFetch(() => list())
    render(<AlertsPage />)
    await screen.findByRole('heading', { name: /Ethereum \/ USD/ })
    FakeEventSource.last!.fail(2)
    expect(screen.getByText('Checking every 30 s')).toBeTruthy()
    const before = fetchMock.mock.calls.length
    await act(async () => { await vi.advanceTimersByTimeAsync(30_500) })
    expect(fetchMock.mock.calls.length).toBe(before + 1)
  })

  it('falls back after repeated errors, and without EventSource support', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    mockFetch(() => list())
    render(<AlertsPage />)
    await screen.findByRole('heading', { name: /Ethereum \/ USD/ })
    FakeEventSource.last!.fail(0)
    expect(screen.queryByText('Reconnecting')).toBeNull()
    await act(async () => { await vi.advanceTimersByTimeAsync(2_100) })
    expect(screen.getByText('Reconnecting')).toBeTruthy()
    FakeEventSource.last!.fail(0); FakeEventSource.last!.fail(0)
    expect(screen.getByText('Checking every 30 s')).toBeTruthy()
    cleanup()
    vi.stubGlobal('EventSource', undefined)
    render(<AlertsPage />)
    expect(await screen.findByText('Checking every 30 s')).toBeTruthy()
  })

  it('closes the stream while the tab is hidden and reopens one after quick switching', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    mockFetch(() => list())
    render(<AlertsPage />)
    await screen.findByRole('heading', { name: /Ethereum \/ USD/ })
    const first = FakeEventSource.last!
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true)
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(first.readyState).toBe(2)
    for (const value of [false, true, false, true, false]) { hidden.mockReturnValue(value); act(() => { document.dispatchEvent(new Event('visibilitychange')) }) }
    expect(FakeEventSource.opened).toBe(1)
    await act(async () => { await vi.advanceTimersByTimeAsync(1_100) })
    expect(FakeEventSource.opened).toBe(2)
    hidden.mockRestore()
  })

  it('has empty and error states', async () => {
    mockFetch(() => list([]))
    render(<AlertsPage />)
    expect(await screen.findByText(/No alerts are stored yet/)).toBeTruthy()
    cleanup()
    let calls = 0
    mockFetch(() => (++calls <= 2 ? fail(500, 'Alerts are unavailable.') : list()))
    render(<AlertsPage />)
    fireEvent.click(await screen.findByRole('button', { name: /Try again/ }, { timeout: 4_000 }))
    expect(await screen.findByRole('heading', { name: /Ethereum \/ USD/ })).toBeTruthy()
  })
})

describe('evidence report', () => {
  it('contains the stored alert and assessment unchanged', () => {
    const data = demoWithAdaptive(), own = (data.adaptive as typeof adaptive).alerts[0]
    const report = buildReport(data, own, data.events[0])
    expect(report.alert).toEqual(own)
    expect(report.assessment).toEqual(data.events[0])
    expect(report.run_id).toBe(data.run_id)
  })

  it('prints only the selected alert', async () => {
    const print = vi.fn()
    vi.stubGlobal('print', print)
    await open(demoWithAdaptive(), `&day=${ALERT_ONLY_DAY}`)
    fireEvent.click(screen.getByRole('button', { name: /Print report/ }))
    expect(print).toHaveBeenCalled()
    expect(document.documentElement.classList.contains('print-alert')).toBe(true)
    window.dispatchEvent(new Event('afterprint'))
    await waitFor(() => expect(document.documentElement.classList.contains('print-alert')).toBe(false))
  })
})
