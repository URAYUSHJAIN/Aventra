import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { CLAIMS } from '../../data/patentClaims'
import { PatentPage } from '../../pages/PatentPage'
import { fail, mockFetch, ok } from '../../test/fetchMock'
import { alert, attribution, demoWithAdaptive } from '../../test/fixtures/adaptive'
import type { Intelligence, MarketAlert, TriggerName } from '../../types/api'
import { fmtDate } from '../../utils/format'
import { adaptiveOnlyDay, demoInstruments, fixedLimitDay } from './demoDays'

const LIMIT: Partial<Record<TriggerName, number>> = { adaptive_limit: 0.41, fixed_threshold: 0.65 }
const make = (trading_date: string, names: TriggerName[], over: Partial<MarketAlert> = {}): MarketAlert => ({
  ...alert, instrument_id: 'CRYPTO:BTC-USDT', alert_id: `AL-${trading_date}`, trading_date, score: names.includes('fixed_threshold') ? 0.87 : 0.52, triggers: names.map((name) => ({ name, label: name, value: 0.5, limit: LIMIT[name] ?? 1 })), ...over,
})
const result = (id: string, name: string, assetClass: 'crypto' | 'forex', change?: Parameters<typeof demoWithAdaptive>[0]): Intelligence => {
  const base = demoWithAdaptive(change)
  return { ...base, instrument_id: id, asset: { ...base.asset, instrument_id: id, name, asset_class: assetClass } }
}
const data = result('CRYPTO:BTC-USDT', 'Bitcoin', 'crypto')
const [d1, d2, d3, latest] = data.adaptive!.status === 'ok' ? data.adaptive!.series.map((d) => d.date) : []
const stored = [make(d3, ['fixed_threshold', 'adaptive_limit']), make(d2, ['adaptive_limit'], { state: 'turbulent_unusual' }), make(d1, ['adaptive_limit'])]
const visit = (query: string, alerts: MarketAlert[] | 'down' = stored, shown: Intelligence = data) => {
  window.history.replaceState(null, '', `/patent${query}`)
  const fetchMock = mockFetch((url) => (url.includes('/api/alerts') ? (alerts === 'down' ? fail(500, 'Alerts are unavailable.') : ok({ alerts, latest_event_id: null })) : url.includes(`/api/intelligence/${encodeURIComponent(shown.instrument_id)}`) ? ok(shown) : fail(404, 'not found')))
  render(<PatentPage />)
  return fetchMock
}
const step = (n: number) => screen.findByText(`Step ${n} of 5`)
const press = (key: string) => fireEvent.keyDown(document.activeElement ?? document.body, { key })

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState(null, '', '/') })

describe('rules for the days of the demo', () => {
  it('takes the newest day whose only trigger is the adaptive limit, whatever its state', () => {
    expect(adaptiveOnlyDay([...stored].reverse())?.trading_date).toBe(d2)
    expect(adaptiveOnlyDay([make(d3, ['adaptive_limit', 'escalation']), make(d2, ['adaptive_limit'], { withdrawn: true }), make(d1, ['adaptive_limit'])])?.trading_date).toBe(d1)
    expect(adaptiveOnlyDay([make(d3, ['fixed_threshold', 'adaptive_limit'])])).toBeNull()
    expect(fixedLimitDay(stored)?.trading_date).toBe(d3)
  })

  it('takes Bitcoin first, then the instrument with the newest fitting day', () => {
    const other = (id: string, date: string) => make(date, ['adaptive_limit'], { instrument_id: id })
    expect(demoInstruments([other('A:1', d1), other('B:2', d3), ...stored])).toEqual(['CRYPTO:BTC-USDT', 'B:2', 'A:1'])
    expect(demoInstruments([other('A:1', d1), make(d3, ['fixed_threshold'])])).toEqual(['A:1'])
  })
})

describe('patent demo', () => {
  it('opens from the header button, moves focus to each step and closes with Escape', async () => {
    visit('')
    fireEvent.click(screen.getByRole('link', { name: /Show me the patent idea in 60 seconds/ }))
    expect(window.location.search).toBe('?demo=1')
    await step(1)
    expect(document.activeElement?.textContent).toBe('Every asset has its own normal.')
    press('ArrowRight')
    await step(2)
    expect(document.activeElement?.textContent).toBe('A fixed limit of 0.65 misses this day. The adaptive limit of 0.41 catches it.')
    expect(screen.getByText(new RegExp(`On ${fmtDate(d2)} Bitcoin scored 0.52`))).toBeTruthy()
    expect(screen.getByText(/An extra flag is not proof that the flag is correct\. On crypto as a whole the fixed limit did better in our test \(EXP-08\)/i)).toBeTruthy()
    expect(screen.getByRole('link', { name: `Open ${fmtDate(d2)}` }).getAttribute('href')).toBe(`/intelligence?id=CRYPTO:BTC-USDT&day=${d2}#limit`)
    expect(screen.getByRole('button', { name: 'Step 2: Own limit' }).getAttribute('aria-current')).toBe('step')
    press('ArrowRight')
    await step(3)
    const [a, b] = attribution.contributions
    expect(document.activeElement?.textContent).toBe(`Why: ${a.label.toLowerCase()} ${a.percent.toFixed(0)}% and ${b.label.toLowerCase()} ${b.percent.toFixed(0)}% of the score.`)
    press('ArrowLeft')
    await step(2)
    press('Escape')
    expect(screen.queryByText(/Step 2 of 5/)).toBeNull()
    expect(window.location.search).toBe('')
    expect(document.activeElement?.textContent).toContain('Show me the patent idea')
  })

  it('tells the last two steps from the latest result and ends at the claims', async () => {
    visit('?demo=1')
    await step(1)
    fireEvent.click(screen.getByRole('button', { name: 'Step 4: It moves' }))
    const limit = data.adaptive!.status === 'ok' ? data.adaptive!.current : null
    expect(document.activeElement?.textContent).toContain(`on the latest day it is ${limit!.limit!.toFixed(2)}`)
    expect(screen.getByRole('heading', { level: 4, name: new RegExp(`${fmtDate(latest)}, latest day`) })).toBeTruthy()
    expect(screen.getByText(/The latest score of 0.00 is not flagged/).textContent).not.toMatch(/would have flagged/)
    press('ArrowRight')
    expect(document.activeElement?.textContent).toBe('A big day is caught by both.')
    expect(screen.getByText(/Provisional limit settings, not validated\. The application is published, not granted/)).toBeTruthy()
    press('ArrowRight')
    await step(5)
    fireEvent.click(screen.getByRole('button', { name: /See every claim/ }))
    expect(document.activeElement?.id).toBe('claims-title')
  })

  it('shows the limit of the current result when a stored alert is from a run with other settings', async () => {
    visit('?demo=1', [make(d2, ['adaptive_limit'], { triggers: [{ name: 'adaptive_limit', label: 'Adaptive limit', value: 0.52, limit: 0.2 }] })])
    await step(1)
    press('ArrowRight')
    expect(document.activeElement?.textContent).toBe('A fixed limit of 0.65 misses this day. The adaptive limit of 0.41 catches it.')
  })

  it('says when the limit is at its fixed minimum instead of naming the market', async () => {
    const low = result('CRYPTO:BTC-USDT', 'Bitcoin', 'crypto', (b) => ({ ...b, current: { ...b.current, limit: 0.35 } }))
    visit('?demo=1', stored, low)
    await step(1)
    fireEvent.click(screen.getByRole('button', { name: 'Step 4: It moves' }))
    expect(screen.getByText(/It is at its fixed minimum of 0.35/).textContent).not.toMatch(/market raises/)
  })

  it('tells the demo with another instrument when Bitcoin has no fitting day', async () => {
    const forex = result('FX:USDINR', 'US dollar', 'forex')
    visit('?demo=1', [make(d2, ['adaptive_limit'], { withdrawn: true }), make(d2, ['adaptive_limit'], { instrument_id: 'FX:USDINR' })], forex)
    await step(1)
    press('ArrowRight')
    expect(screen.getByText(/US dollar scored 0.52/)).toBeTruthy()
    expect(screen.getByText(/On forex the adaptive limit found more .* with more false alarms\. On crypto as a whole the fixed limit did better\./)).toBeTruthy()
    expect(screen.getByRole('link', { name: `Open ${fmtDate(d2)}` }).getAttribute('href')).toBe(`/intelligence?id=FX:USDINR&day=${d2}#limit`)
  })

  it.each([['no alert is stored', []], ['no day fits the rule', [make(d3, ['fixed_threshold', 'adaptive_limit'])]], ['the day has left the window', [make('2020-01-01', ['adaptive_limit'])]], ['the current run no longer flags the day', [make(d1, ['adaptive_limit'])]]] as Array<[string, MarketAlert[]]>)('says so when %s', async (_case, alerts) => {
    const fetchMock = visit('?demo=1', alerts)
    const empty = alerts.length === 0
    expect(await screen.findByRole('heading', { name: empty ? 'Analyse Bitcoin first' : 'No stored day fits this demo' })).toBeTruthy()
    expect(screen.getByRole('link', { name: empty ? /Analyse Bitcoin/ : /Analyse another instrument/ }).getAttribute('href')).toBe(empty ? '/intelligence?id=CRYPTO:BTC-USDT' : '/intelligence')
    if (empty) expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/api/intelligence/'))).toBe(false)      // opening the demo never starts an analysis
  })

  it('reports a failed request', async () => {
    visit('?demo=1', 'down')
    expect((await screen.findByRole('alert', {}, { timeout: 4_000 })).textContent).toContain('Alerts are unavailable.')
  })
})

describe('claims', () => {
  const link = () => within(screen.getByText('Tolerance adjusted to the volatility regime').closest('li')!).getByRole('link').getAttribute('href')

  it('opens a day that only the adaptive limit caught, and the latest day without one', async () => {
    visit('')
    await waitFor(() => expect(link()).toBe(`/intelligence?id=CRYPTO:BTC-USDT&day=${d2}#limit`))
    cleanup()
    visit('', [])
    expect(link()).toBe('/intelligence?id=CRYPTO:BTC-USDT#limit')
  })

  it('shows every element once in the coverage bar, names it and goes to it', () => {
    visit('', [])
    const all = CLAIMS.flatMap((c) => c.elements)
    const bar = screen.getByRole('toolbar', { name: /All claimed elements/ }), segments = within(bar).getAllByRole('button')
    expect(segments).toHaveLength(all.length)
    expect(segments.filter((s) => s.tabIndex === 0)).toHaveLength(1)
    segments[0].focus()
    fireEvent.keyDown(segments[0], { key: 'ArrowRight' })
    expect(document.activeElement).toBe(segments[1])
    expect(document.querySelector('.coverage-name')?.textContent).toContain(all[1].element)
    fireEvent.click(screen.getByRole('button', { name: /^Not implemented/ }))
    fireEvent.click(segments[0])      // hidden by the filter: the filter is lifted
    expect(document.activeElement?.textContent).toContain(all[0].element)
  })

  it('copies the application number, and offers the text where the clipboard is missing', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    visit('', [])
    fireEvent.click(screen.getByRole('button', { name: 'Copy application number' }))
    expect(await screen.findByText('Copied.')).toBeTruthy()
    expect(writeText).toHaveBeenCalledWith('202611136513')
    cleanup()
    vi.stubGlobal('navigator', { ...navigator, clipboard: undefined })
    visit('', [])
    fireEvent.click(screen.getByRole('button', { name: 'Copy application number' }))
    expect((await screen.findByRole('textbox', { name: 'Text to copy' }) as HTMLInputElement).value).toBe('202611136513')
    expect(screen.getByText(/Could not copy/)).toBeTruthy()
  })
})
