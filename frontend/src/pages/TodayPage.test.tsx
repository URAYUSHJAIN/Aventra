import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { PeerContext } from '../components/today/PeerContext'
import { fail, mockFetch, ok } from '../test/fetchMock'
import { alert } from '../test/fixtures/adaptive'
import type { PeerComparison, TodayList, TodayRow } from '../types/api'
import { readWatched, SAME_VISIT_MS, startVisit } from '../utils/watch'
import { TodayPage } from './TodayPage'

// Shapes only: these are not measurements.
const row = (instrument_id: string, short_name: string, over: Partial<TodayRow> = {}): TodayRow => ({
  instrument_id, symbol: instrument_id.split(':')[1], name: `${short_name} / USDT`, short_name, asset_class: 'crypto', exchange: 'BINANCE', date: '2026-12-23', in_progress: false, score: 0.3, fixed_limit: 0.65, adaptive_limit: 0.6,
  ratio: 0.5, unusual: false, state: 'calm_usual', triggers: [], driver: null, no_limit_reason: null, analysed_at: '2026-12-24T09:00:00Z', freshness: { status: 'current', missed_sessions: 0, expected_date: null }, ...over,
})
const list = (ranked: TodayRow[], without_limit: TodayRow[] = []): TodayList => ({ generated_at: '2026-12-24T10:00:00Z', analysed: ranked.length + without_limit.length, ranked, without_limit, method: { ranking: '', unusual: 'Unusual: reached its limit.', validated: false } })
const full = list([
  row('CRYPTO:ETH-USDT', 'Ethereum', { score: 0.45, adaptive_limit: 0.3, ratio: 1.5, unusual: true, triggers: ['adaptive_limit', 'deviation_consensus'], driver: { label: 'Price return', percent: 41.6, source: 'attribution' } }),
  row('FX:USDINR', 'USD/INR', { asset_class: 'forex', exchange: 'FX' }),
  row('CRYPTO:OLD-USDT', 'Oldcoin', { ratio: 2, unusual: true, date: '2026-12-18', freshness: { status: 'older', missed_sessions: 5, expected_date: '2026-12-23' } }),
], [row('CRYPTO:NEW-USDT', 'Newcoin', { adaptive_limit: null, ratio: null, no_limit_reason: 'The adaptive limit needs at least 120 earlier scores; 60 are available.' })])
const names = (root: ParentNode = document) => [...root.querySelectorAll('.today-row h3')].map((h) => h.textContent)

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); window.localStorage.clear(); window.history.replaceState(null, '', '/') })

describe('unusual today', () => {
  it('lists current assets in the given order, older and unranked ones separately', async () => {
    mockFetch(() => ok(full))
    render(<TodayPage />)
    expect(names(await screen.findByRole('region', { name: 'Ranked assets' }))).toEqual(['Ethereum', 'USD/INR'])
    const older = screen.getByRole('region', { name: 'Older data' })
    expect(names(older)).toEqual(['Oldcoin'])
    expect(older.textContent).toContain('older · 5 days missing')
    expect(screen.getByRole('region', { name: 'Not ranked' }).textContent).toContain('60 are available')
    expect(screen.getByText('1 of 2')).toBeTruthy()      // the older unusual asset is not counted as current
  })

  it('shows score, both limits, signals, driver, date and the link of a row', async () => {
    mockFetch(() => ok(full))
    render(<TodayPage />)
    const first = (await screen.findByRole('link', { name: 'Ethereum' })).closest('li')!
    expect(within(first).getByRole('img', { name: 'Score 0.45; fixed limit 0.65; adaptive limit 0.30' })).toBeTruthy()
    expect(first.textContent).toContain('1.50×')
    expect(first.textContent).toContain('Mainly the price move (42\u00a0%)')
    expect(first.textContent).toContain('own limit, deviation metrics')
    expect(screen.getByRole('link', { name: 'USD/INR' }).closest('li')!.textContent).toContain('No signal')
    expect(first.querySelector('time')?.getAttribute('datetime')).toBe('2026-12-23')
    expect(within(first).getByRole('link').getAttribute('href')).toBe('/intelligence?id=CRYPTO%3AETH-USDT')
  })

  it('filters by class and keeps the choice in the address', async () => {
    mockFetch(() => ok(full))
    render(<TodayPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Forex 1' }))
    expect(names()).toEqual(['USD/INR'])
    expect(window.location.search).toBe('?class=forex')
    fireEvent.click(screen.getByRole('button', { name: 'All 4' }))
    expect(names()).toHaveLength(4)
  })

  it('has an empty state and an error state with retry', async () => {
    mockFetch(() => ok(list([])))
    render(<TodayPage />)
    expect(await screen.findByText(/No analysis is stored yet/)).toBeTruthy()
    cleanup()
    let broken = true
    mockFetch(() => (broken ? fail(400, 'Broken.') : ok(full)))
    render(<TodayPage />)
    expect((await screen.findByRole('alert')).textContent).toContain('Broken.')
    broken = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('link', { name: 'Ethereum' })).toBeTruthy()
  })
})

describe('watched assets', () => {
  const alerts = [
    { ...alert, alert_id: 'a1', instrument_id: 'CRYPTO:ETH-USDT', name: 'Ethereum / USDT', first_seen_at: '2026-12-24T08:00:00Z' },
    { ...alert, alert_id: 'a2', instrument_id: 'CRYPTO:ETH-USDT', name: 'Seen before', first_seen_at: '2026-12-20T08:00:00Z' },
    { ...alert, alert_id: 'a3', instrument_id: 'FX:USDINR', name: 'Not watched', first_seen_at: '2026-12-24T08:00:00Z' },
    { ...alert, alert_id: 'a4', instrument_id: 'CRYPTO:ETH-USDT', name: 'Withdrawn', withdrawn: true, first_seen_at: '2026-12-24T08:00:00Z' },
  ]
  const open = async () => { const fetch = mockFetch((url) => ok(url.startsWith('/api/alerts') ? { alerts, latest_event_id: null } : full)); render(<TodayPage />); await screen.findByRole('link', { name: 'Ethereum' }); return fetch }

  it('stars a row in this browser only and filters by the stars', async () => {
    const fetch = await open()
    const star = screen.getByRole('button', { name: /Watch Ethereum/ })
    expect(star.getAttribute('aria-pressed')).toBe('false')
    fireEvent.click(star)
    expect(star.getAttribute('aria-pressed')).toBe('true')
    expect(readWatched()).toEqual(['CRYPTO:ETH-USDT'])
    expect(fetch.mock.calls.every(([, init]) => init?.method === 'GET')).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: /Watched 1/ }))
    expect(names()).toEqual(['Ethereum'])
    fireEvent.click(screen.getByRole('button', { name: /Watch Ethereum/ }))
    expect(readWatched()).toEqual([])
    expect(screen.getByText(/No asset is starred yet/)).toBeTruthy()
  })

  it('lists only alerts of watched assets first stored after the previous visit', async () => {
    window.localStorage.setItem('aventra-watched', '["CRYPTO:ETH-USDT"]')
    window.localStorage.setItem('aventra-today-visit', JSON.stringify({ previous: null, latest: '2026-12-22T10:00:00Z' }))
    await open()
    const link = await screen.findByRole('link', { name: /Ethereum \/ USDT/ })
    expect(link.getAttribute('href')).toBe('/intelligence?id=CRYPTO%3AETH-USDT&day=2026-12-04')
    expect(document.querySelectorAll('.today-new li')).toHaveLength(1)
  })

  it('does not ask for alerts at the first visit or without a star', async () => {
    const fetch = await open()
    expect(screen.getByText(/Star an asset/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Watch Ethereum/ }))
    expect(screen.getByText(/from your next visit on/)).toBeTruthy()
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('works when storage is blocked and says that stars are not kept', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked') })
    await open()
    fireEvent.click(screen.getByRole('button', { name: /Watch Ethereum/ }))
    expect(screen.getByRole('button', { name: /Watch Ethereum/ }).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByText(/This browser blocks storage/)).toBeTruthy()
  })

  it('follows another tab and ignores damaged storage', async () => {
    window.localStorage.setItem('aventra-watched', '{broken')
    await open()
    expect(readWatched()).toEqual([])
    window.localStorage.setItem('aventra-watched', '["FX:USDINR", 7]')
    act(() => { window.dispatchEvent(new StorageEvent('storage', { key: 'aventra-watched' })) })
    expect(screen.getByRole('button', { name: /Watch USD\/INR/ }).getAttribute('aria-pressed')).toBe('true')
  })

  it('keeps the previous visit while the page is reloaded within the same visit', () => {
    const at = (ms: number) => new Date(Date.UTC(2026, 11, 24, 10) + ms)
    expect(startVisit(at(0))).toBeNull()
    expect(startVisit(at(60_000))).toBeNull()
    expect(startVisit(at(SAME_VISIT_MS))).toBe(at(0).toISOString())
    expect(startVisit(at(SAME_VISIT_MS + 60_000))).toBe(at(0).toISOString())
  })
})

describe('peer context', () => {
  const peers: PeerComparison = { status: 'ok', sentence: 'Only Bitcoin was unusual among 10 analysed crypto assets.', instrument_id: 'CRYPTO:BTC-USDT', day: '2026-12-23', asset_class: 'crypto', compared: 10, unusual: 1, asset_unusual: true, wider_move_possible: false, definition: 'd', limits: { min_assets: 5, wide_min: 2, wide_share: 0.3, validated: false } }

  it('shows the sentence of the requested day and asks again for another day', async () => {
    const fetch = mockFetch(() => ok(peers))
    const { rerender } = render(<PeerContext instrumentId="CRYPTO:BTC-USDT" day="2026-12-23" />)
    expect((await screen.findByText(/Only Bitcoin was unusual/)).textContent).toContain('not validated')
    expect(fetch.mock.calls[0][0]).toBe('/api/today/peers/CRYPTO%3ABTC-USDT?day=2026-12-23')
    rerender(<PeerContext instrumentId="CRYPTO:BTC-USDT" day="2026-12-22" />)
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    expect(fetch.mock.calls[1][0]).toContain('day=2026-12-22')
  })

  it('says when there is not enough to compare or the service fails', async () => {
    mockFetch(() => ok({ ...peers, status: 'not_enough_assets', sentence: 'Not enough analysed assets to compare.' }))
    render(<PeerContext instrumentId="CRYPTO:BTC-USDT" day="2026-12-23" />)
    expect((await screen.findByText('Not enough analysed assets to compare.')).textContent).not.toContain('validated')
    cleanup()
    mockFetch(() => fail(400, 'x'))
    render(<PeerContext instrumentId="CRYPTO:BTC-USDT" day="2026-12-23" />)
    expect(await screen.findByText('The comparison with other assets is unavailable.')).toBeTruthy()
  })
})
