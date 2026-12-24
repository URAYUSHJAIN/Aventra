import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { mockFetch, ok } from '../test/fetchMock'
import { alert } from '../test/fixtures/adaptive'
import type { MarketAlert } from '../types/api'
import { AlertsPage } from './AlertsPage'

class FakeStream extends EventTarget {
  static CLOSED = 2
  static last: FakeStream | null = null
  readyState = 1
  onerror: (() => void) | null = null
  constructor() { super(); FakeStream.last = this }
  close() { this.readyState = 2 }
  send(type: string, data: unknown) { act(() => { this.dispatchEvent(new MessageEvent(type, { data: JSON.stringify(data) })) }) }
}
const make = (instrument_id: string, name: string, trading_date: string, over: Partial<MarketAlert> = {}): MarketAlert =>
  ({ ...alert, alert_id: `AL-${instrument_id}-${trading_date}`, instrument_id, symbol: instrument_id.split(':')[1], name, trading_date, first_seen_at: '2026-12-23T18:00:00Z', severity: 'LOW', ...over })
const stored = [
  make('CRYPTO:BTC-USD', 'BTC / USD', '2026-12-04', { severity: 'HIGH' }), make('CRYPTO:CB-BTC-USD', 'BTC / USD', '2026-12-04', { first_seen_at: '2026-12-23T19:00:00Z', severity: 'CRITICAL' }),
  make('FX:USDINR', 'US Dollar / Indian Rupee', '2026-11-20', { first_seen_at: '2026-12-23T20:00:00Z' }), make('CRYPTO:BTC-USD', 'BTC / USD', '2026-12-19'),
]
const rows = () => [...document.querySelectorAll<HTMLElement>('.alert-row')]
const names = () => rows().map((r) => `${r.querySelector('time')!.getAttribute('datetime')} ${r.querySelector('.alert-row-listing')!.textContent}`)
const openRows = () => screen.getAllByRole('button', { expanded: true })
const load = async (alerts = stored, query = '') => {
  window.history.replaceState(null, '', `/alerts${query}`)
  mockFetch(() => ok({ alerts, latest_event_id: null }))
  render(<AlertsPage />)
  await screen.findByRole('group', { name: 'Filter by severity' })
}

beforeEach(() => { FakeStream.last = null; vi.stubGlobal('EventSource', FakeStream) })
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); window.history.replaceState(null, '', '/') })

describe('alerts list', () => {
  it('sorts by day, then by the time an alert was stored, under month headings', async () => {
    await load()
    expect(names().map((n) => n.slice(0, 10))).toEqual(['2026-12-19', '2026-12-04', '2026-12-04', '2026-11-20'])
    expect(names()[1]).toContain('Coinbase')      // stored after the other alert of this day
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['December 2026', 'November 2026'])
  })

  it('reads the older alerts of the chosen instrument when the list is full', async () => {
    window.history.replaceState(null, '', '/alerts?instrument=MF-IN:122639')
    const full = Array.from({ length: 100 }, (_, i) => make('FX:USDINR', 'US Dollar / Indian Rupee', new Date(Date.UTC(2026, 11, 20) - i * 86_400_000).toISOString().slice(0, 10)))
    mockFetch((url) => ok({ alerts: String(url).includes('instrument=') ? [make('MF-IN:122639', 'Parag Parikh', '2025-01-15')] : full, latest_event_id: null }))
    render(<AlertsPage />)
    await screen.findByText(/Parag Parikh/, { selector: 'h3 span' })
    expect(rows()).toHaveLength(1)
    expect(screen.queryByText(/No stored alert matches/)).toBeNull()
  })

  it('opens the first row only, and opens and closes the others in place', async () => {
    await load()
    expect(openRows()).toHaveLength(1)
    expect(rows()[0].contains(openRows()[0])).toBe(true)
    expect(screen.getAllByRole('article')).toHaveLength(1)
    const third = within(rows()[2]).getByRole('button', { expanded: false })
    fireEvent.click(third)
    expect(openRows()).toHaveLength(2)
    expect(within(rows()[2]).getByRole('article', { name: 'Why this day raised an alert' })).toBeTruthy()
    fireEvent.click(third)
    expect(within(rows()[2]).queryByRole('article')).toBeNull()
  })

  it('names the venue when two listings of one asset raise an alert on the same day', async () => {
    await load()
    expect(names()[1]).toMatch(/Coinbase · 1 other listing$/)
    expect(names()[2]).toMatch(/Binance · 1 other listing$/)
    expect(names()[0]).not.toMatch(/other listing/)
    fireEvent.click(within(rows()[2]).getByRole('button', { expanded: false }))
    expect(within(rows()[2]).getByText(/also raised an alert on this day at Coinbase/)).toBeTruthy()
  })

  it('keeps the filters in the address and reads them from it', async () => {
    await load()
    fireEvent.click(screen.getByRole('button', { name: 'High 1' }))
    expect(rows()).toHaveLength(1)
    expect(window.location.search).toBe('?severity=HIGH')
    fireEvent.click(screen.getByRole('button', { name: 'High 1' }))
    fireEvent.change(screen.getByRole('combobox', { name: 'Instrument' }), { target: { value: 'FX:USDINR' } })
    expect(new URLSearchParams(window.location.search).get('instrument')).toBe('FX:USDINR')
    expect(names()).toHaveLength(1)
    cleanup()
    await load(stored, '?instrument=CRYPTO:BTC-USD&severity=LOW')
    expect(names().map((n) => n.slice(0, 10))).toEqual(['2026-12-19'])
    cleanup()
    await load(stored, '?instrument=XNAS:AAPL')
    expect(screen.getByText('No stored alert matches these filters.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Show all alerts' }))
    expect(rows()).toHaveLength(4)
    expect(window.location.search).toBe('')
  })

  it('holds new alerts while the reader is further down, counts each once and shows them on request', async () => {
    await load()
    const top = vi.spyOn(document.querySelector('.alert-list')!, 'getBoundingClientRect').mockReturnValue({ top: -500 } as DOMRect)
    const eth = make('CRYPTO:ETH-USDT', 'ETH / USDT', '2026-12-22'), sol = make('CRYPTO:SOL-USDT', 'SOL / USDT', '2026-12-23')
    for (const a of [eth, sol, eth, { ...sol, severity: 'MEDIUM' }]) FakeStream.last!.send('alert', a)      // a reconnect repeats the last minute
    expect(rows()).toHaveLength(4)
    fireEvent.click(screen.getByRole('button', { name: '2 new alerts' }))
    expect(names().slice(0, 2).map((n) => n.slice(0, 10))).toEqual(['2026-12-23', '2026-12-22'])
    expect(document.activeElement?.textContent).toContain('SOL / USDT')
    expect(rows()[0].textContent).toContain('MEDIUM')
    expect(screen.queryByRole('button', { name: /new alert/ })).toBeNull()
    expect(openRows()[0].textContent).toContain('BTC / USD')      // the open row stays the one that was being read
    top.mockReturnValue({ top: 200 } as DOMRect)
    FakeStream.last!.send('alert', make('CRYPTO:ADA-USDT', 'ADA / USDT', '2026-12-23'))
    expect(rows()).toHaveLength(7)
  })

  it('ends the "new" mark after the row has been on screen for three seconds', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    await load()
    FakeStream.last!.send('alert', make('CRYPTO:ETH-USDT', 'ETH / USDT', '2026-12-22'))
    expect(screen.getByText('new')).toBeTruthy()
    await act(async () => { await vi.advanceTimersByTimeAsync(3_100) })
    expect(screen.queryByText('new')).toBeNull()
  })

  it('labels a withdrawn alert and the two newer states in plain words', async () => {
    await load([make('FX:USDINR', 'US Dollar / Indian Rupee', '2026-12-01', { withdrawn: true, state: 'flagged_fixed_only' }), make('FX:USDJPY', 'US Dollar / Yen', '2026-11-30', { state: 'escalation_alert' })])
    expect(within(rows()[0]).getByText('withdrawn')).toBeTruthy()
    expect(within(rows()[0]).getByText(/State of the day: Above the fixed limit only/)).toBeTruthy()
    fireEvent.click(within(rows()[1]).getByRole('button', { expanded: false }))
    expect(within(rows()[1]).getByText(/State of the day: Unusual behaviour built up over several days/)).toBeTruthy()
  })
})
