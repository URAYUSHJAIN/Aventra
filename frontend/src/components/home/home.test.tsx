import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { Home } from '../../pages/Home'
import { AboutPage } from '../../pages/AboutPage'
import { Navbar } from '../common/Navbar'
import { AnswerCard, newestAlert } from './AnswerCard'
import { fail, mockFetch, ok } from '../../test/fetchMock'
import fixture from '../../test/fixtures/intelligence-demo.json'
import type { MarketAlert } from '../../types/api'

const alert = (over: Partial<MarketAlert>) => ({ alert_id: 'a', instrument_id: 'TEST:DEMO', name: 'Demo asset', trading_date: '2026-01-05', first_seen_at: '2026-01-06T00:00:00Z', narrative: 'Trading volume explains most of the score.', triggers: [{ name: 'adaptive_limit', label: 'x', value: .5, limit: .4 }], ...over }) as MarketAlert
const watchlist = { name: 'default', items: [{ instrument_id: 'TEST:DEMO', symbol: 'DEMO', name: 'Demo asset' }] }
const snapshot = (last: number) => ({ items: [{ instrument_id: 'TEST:DEMO', status: 'ok', snapshot: { instrument: { symbol: 'DEMO', name: 'Demo asset', currency: 'USD' }, value_kind: 'price', last, change_pct: 1, change_bp: null, as_of: '2026-01-05T00:00:00Z', volume: null, quality: { stale: false }, data_source: { provider: 'test' }, series: [{ timestamp: '2026-01-04T00:00:00Z', close: 1 }, { timestamp: '2026-01-05T00:00:00Z', close: last }] } }] })

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('hero answer card', () => {
  it('shows the newest standing alert with a link to that day', async () => {
    mockFetch(() => ok({ alerts: [alert({ alert_id: 'old' }), alert({ alert_id: 'new', trading_date: '2026-02-01', instrument_id: 'CRYPTO:BTC-USDT' }), alert({ alert_id: 'gone', trading_date: '2026-03-01', withdrawn: true })], latest_event_id: null }))
    render(<AnswerCard />)
    expect(screen.getByRole('status').textContent).toMatch(/Loading/)
    expect((await screen.findByRole('link', { name: /See why/ })).getAttribute('href')).toBe('/intelligence?id=CRYPTO%3ABTC-USDT&day=2026-02-01')
    expect(screen.getByRole('heading', { name: 'The day scored above the asset’s own limit.' })).toBeTruthy()
    expect(screen.getByText('Trading volume explains most of the score.')).toBeTruthy()
    expect(screen.getByText(/not validated/)).toBeTruthy()
  })

  it.each([['no alert', () => ok({ alerts: [], latest_event_id: null }), /No unusual day is stored yet/], ['an error', () => fail(500, 'boom'), /could not be loaded/]] as const)('says so when there is %s and offers Bitcoin', async (_, route, heading) => {
    mockFetch(route)
    render(<AnswerCard />)
    expect(await screen.findByRole('heading', { name: heading }, { timeout: 4000 })).toBeTruthy()
    expect(screen.getByRole('link', { name: /Analyse Bitcoin/ }).getAttribute('href')).toBe('/intelligence?id=CRYPTO:BTC-USDT')
    expect(screen.queryByRole('link', { name: /See why/ })).toBeNull()
  })

  it('returns nothing when every alert was withdrawn', () => {
    expect(newestAlert([alert({ withdrawn: true })])).toBeUndefined()
  })
})

describe('home page', () => {
  const route = (url: string) => {
    if (url.includes('/api/watchlists/default')) return ok(watchlist)
    if (url.includes('/api/intelligence/TEST%3ADEMO')) return ok(fixture)
    if (url.includes('/api/alerts')) return ok({ alerts: [], latest_event_id: null })
    if (url.includes('/api/market/snapshots')) return ok(snapshot(10))
    return fail(404, 'not found')
  }

  it('keeps the short order, asks for the watchlist once and for the summary view', async () => {
    const fetchMock = mockFetch(route)
    render(<Home />)
    await screen.findByText(/Checked \d\d:\d\d/)
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes('?view=summary'))).toBe(true))
    expect(fetchMock.mock.calls.filter(([url]) => String(url).includes('/api/watchlists/default')).length).toBe(1)
    expect([...document.querySelectorAll('main > section')].map((s) => s.id || s.className)).toEqual(['home', 'market', 'intelligence', 'services', 'closing'])
  })

  it('tints only a row that changed after a refresh', async () => {
    let last = 10
    mockFetch((url) => (url.includes('/api/market/snapshots') ? ok(snapshot(last)) : route(url)))
    render(<Home />)
    await screen.findByText(/Checked/)
    const value = () => document.querySelector('.monitor-list .row-value')!
    expect(value().className).toBe('row-value')
    last = 12
    fireEvent.click(screen.getByRole('button', { name: 'Refresh snapshots' }))
    await waitFor(() => expect(value().className).toBe('row-value is-changed'))
    expect(screen.getByText('Watchlist rows changed: 1.')).toBeTruthy()
  })

  it('has story steps that are buttons: press to keep, Escape to clear', async () => {
    mockFetch(route)
    render(<Home />)
    const step = screen.getByRole('button', { name: /Risk/ })
    expect(step.getAttribute('aria-pressed')).toBe('false')
    fireEvent.click(step)
    expect(step.getAttribute('aria-pressed')).toBe('true')
    await waitFor(() => expect(document.querySelector('.product-layers .is-lit')?.textContent).toMatch(/Risk/))
    fireEvent.keyDown(step, { key: 'Escape' })
    expect(step.getAttribute('aria-pressed')).toBe('false')
    expect(document.querySelector('.product-view .is-dim')).toBeNull()
  })
})

describe('about page', () => {
  it('holds the sections that moved from the home page, under their old ids', () => {
    mockFetch(() => fail(404, 'not found'))
    render(<AboutPage />)
    for (const id of ['why-aventra', 'how-it-works']) expect(document.getElementById(id)).toBeTruthy()
    for (const title of ['Fragmented data', 'Lack of context', 'Information overload', 'Unclear risk', 'Explainable risk']) expect(screen.getByRole('heading', { name: title })).toBeTruthy()
    expect(screen.getByText('Instrument resolution')).toBeTruthy()
  })
})

describe('capabilities menu', () => {
  it('opens with ArrowDown on the first link and returns focus on Escape', () => {
    window.history.replaceState(null, '', '/risk-evidence')
    mockFetch(() => fail(404, 'not found'))
    render(<Navbar />)
    const button = screen.getByRole('button', { name: /Capabilities/ })
    expect(button.getAttribute('aria-current')).toBe('true')
    button.focus()
    fireEvent.keyDown(button, { key: 'ArrowDown' })
    const links = within(document.getElementById('capabilities-menu')!).getAllByRole('link')
    expect(document.activeElement).toBe(links[0])
    expect(links[4].getAttribute('aria-current')).toBe('page')
    fireEvent.keyDown(links[0], { key: 'Escape' })
    expect(document.activeElement).toBe(button)
    expect(button.getAttribute('aria-expanded')).toBe('false')
    window.history.replaceState(null, '', '/')
  })
})
