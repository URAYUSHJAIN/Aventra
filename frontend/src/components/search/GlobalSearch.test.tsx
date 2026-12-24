import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { GlobalSearch } from './GlobalSearch'
import { fail, mockFetch, ok } from '../../test/fetchMock'

const apple = { instrument_id: 'XNAS:AAPL', symbol: 'AAPL', name: 'Apple Inc', asset_class: 'equity', exchange: 'XNAS', country: 'US', currency: 'USD', timezone: 'America/New_York', status: 'active', capabilities: null }
const btc = { instrument_id: 'CRYPTO:BTC-USDT', symbol: 'BTC-USDT', name: 'Bitcoin / TetherUS', asset_class: 'crypto', exchange: 'BINANCE', country: null, currency: 'USDT', timezone: 'UTC', status: 'active', capabilities: null }

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('GlobalSearch', () => {
  it('debounces, lists results with asset-class badges and selects by keyboard', async () => {
    const fetchMock = mockFetch(() => ok({ items: [apple, btc], next_cursor: null, query: 'a', master_size: 2, master_status: 'ok' }))
    const onSelect = vi.fn()
    render(<GlobalSearch onSelect={onSelect} />)
    const input = screen.getByRole('combobox')
    fireEvent.change(input, { target: { value: 'ap' } })
    fireEvent.change(input, { target: { value: 'app' } })
    expect(await screen.findByRole('option', { name: /Apple Inc/ })).toBeTruthy()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(screen.getByText('Crypto')).toBeTruthy()
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ instrument_id: 'CRYPTO:BTC-USDT' }))
  })

  it('does not let old results be chosen while a new query is pending', async () => {
    mockFetch((url) => ok({ items: url.includes('q=bitcoin') ? [btc] : [apple], next_cursor: null, query: 'a', master_size: 2, master_status: 'ok' }))
    const onSelect = vi.fn()
    render(<GlobalSearch onSelect={onSelect} />)
    const input = screen.getByRole('combobox')
    fireEvent.change(input, { target: { value: 'app' } })
    await screen.findByRole('option', { name: /Apple Inc/ })
    fireEvent.change(input, { target: { value: 'bitcoin' } })
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(screen.queryByRole('option')).toBeNull()
    expect(onSelect).not.toHaveBeenCalled()
    await screen.findByRole('option', { name: /Bitcoin/ })
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ instrument_id: 'CRYPTO:BTC-USDT' }))
  })

  it('shows an explicit empty state and an empty-master state', async () => {
    mockFetch(() => ok({ items: [], next_cursor: null, query: 'zzz', master_size: 5, master_status: 'ok' }))
    render(<GlobalSearch />)
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'zzz' } })
    expect(await screen.findByText(/No instruments match/)).toBeTruthy()
    cleanup()
    mockFetch(() => ok({ items: [], next_cursor: null, query: 'x', master_size: 0, master_status: 'empty' }))
    render(<GlobalSearch />)
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'x' } })
    expect(await screen.findByText(/instrument master is empty/)).toBeTruthy()
  })

  const page = (items: unknown[], next: string | null = null) => ok({ items, next_cursor: next, query: 'x', master_size: 2, master_status: 'ok' })
  const type = (value: string) => fireEvent.change(screen.getByRole('combobox'), { target: { value } })
  /** A search API whose answers arrive when the test says so. */
  function slowSearch() {
    const waiting: Array<{ url: string; answer: (body: ReturnType<typeof ok> | ReturnType<typeof fail>) => void }> = []
    mockFetch((url) => new Promise((resolve) => waiting.push({ url, answer: resolve })))
    const request = async (part: string) => { await waitFor(() => expect(waiting.some((w) => w.url.includes(part))).toBe(true)); return waiting.splice(waiting.findIndex((w) => w.url.includes(part)), 1)[0] }
    return { request }
  }

  it('opens the exact match after Enter was pressed before the results arrived', async () => {
    const api = slowSearch(), onSelect = vi.fn()
    render(<GlobalSearch onSelect={onSelect} />)
    type('btc-usdt')
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Enter' })
    const search = await api.request('q=btc-usdt')
    expect(onSelect).not.toHaveBeenCalled()
    search.answer(page([btc, apple]))
    await waitFor(() => expect(onSelect).toHaveBeenCalledTimes(1))
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ instrument_id: 'CRYPTO:BTC-USDT' }))
  })

  it('opens a recommended first result after an early Enter, but leaves an unclear one in the open list', async () => {
    const onSelect = vi.fn()
    mockFetch((url) => page([url.includes('q=bitcoin') ? { ...btc, recommended: true } : apple]))
    render(<GlobalSearch onSelect={onSelect} />)
    type('appl')
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Enter' })
    expect(await screen.findByRole('option', { name: /Apple Inc/ })).toBeTruthy()
    expect(onSelect).not.toHaveBeenCalled()
    type('bitcoin')
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Enter' })
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ instrument_id: 'CRYPTO:BTC-USDT' })))
  })

  it('forgets an early Enter when the text changes', async () => {
    const api = slowSearch(), onSelect = vi.fn()
    render(<GlobalSearch onSelect={onSelect} />)
    type('AAPL')
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Enter' })
    await api.request('q=AAPL')
    type('BTC-USDT')
    ;(await api.request('q=BTC-USDT')).answer(page([btc]))
    expect(await screen.findByRole('option', { name: /Bitcoin/ })).toBeTruthy()
    expect(onSelect).not.toHaveBeenCalled()
  })

  it('keeps the old rows in place while new ones load, without letting them be chosen', async () => {
    const api = slowSearch(), onSelect = vi.fn()
    render(<GlobalSearch onSelect={onSelect} />)
    type('app')
    ;(await api.request('q=app')).answer(page([apple]))
    await screen.findByRole('option', { name: /Apple Inc/ })
    type('appl')
    const old = screen.getByRole('option', { name: /Apple Inc/, hidden: true })
    expect(screen.queryByRole('option')).toBeNull()      // hidden from assistive technology: it does not belong to the new text
    fireEvent.click(old)
    expect(onSelect).not.toHaveBeenCalled()
  })

  it('ignores more results that arrive after the text has changed', async () => {
    const api = slowSearch()
    render(<GlobalSearch />)
    type('bit')
    ;(await api.request('q=bit')).answer(page([btc], 'c2'))
    fireEvent.click(await screen.findByRole('button', { name: 'Load more results' }))
    const more = await api.request('cursor=c2')
    type('bitc')
    const next = await api.request('q=bitc')
    await act(async () => { more.answer(page([apple])); await new Promise((r) => setTimeout(r, 20)) })
    next.answer(page([btc]))
    expect(await screen.findByRole('option', { name: /Bitcoin/ })).toBeTruthy()      // the search is not stuck
    expect(screen.queryByRole('option', { name: /Apple Inc/ })).toBeNull()
  })

  it('says when more results could not be loaded and tries again', async () => {
    let failing = true
    mockFetch((url) => (!url.includes('cursor=') ? page([btc], 'c2') : failing ? fail(500, 'boom') : page([apple])))
    render(<GlobalSearch />)
    type('a')
    const button = await screen.findByRole('button', { name: 'Load more results' })
    expect(button.closest('[role="listbox"]')).toBeNull()
    fireEvent.click(button)
    expect((await screen.findByRole('alert')).textContent).toBe('More results could not be loaded.')
    expect(screen.getAllByRole('option')).toHaveLength(1)
    failing = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('option', { name: /Apple Inc/ })).toBeTruthy()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('describes each row in plain words and shows the server marks only when they are present', async () => {
    const reliance = { ...apple, instrument_id: 'XNSE:RELIANCE', symbol: 'RELIANCE', name: 'RELIANCE INDUSTRIES LTD', exchange: 'XNSE', currency: 'INR', availability: 'needs_key' }
    mockFetch(() => page([{ ...btc, name: 'BTC / USD', symbol: 'BTCUSD', currency: 'USD', recommended: true, availability: 'ready' }, reliance, apple]))
    render(<GlobalSearch />)
    type('a')
    const [first, second, third] = (await screen.findAllByRole('option')).map((row) => row.textContent)
    expect(first).toContain('Bitcoin in US dollars · Binance')
    expect(first).toContain('Recommended')
    expect(first).toContain('Ready')
    expect(second).toContain('RELIANCE · NSE · Indian rupees')
    expect(second).toContain('Needs key')
    expect(second).not.toContain('Recommended')
    expect(third).toBe('Apple IncAAPL · Nasdaq · US dollarsEquity')
    screen.getAllByRole('option').forEach((row) => expect(row.tabIndex).toBe(-1))
  })

  it('scrolls the active row into view, closes when the focus leaves and answers "/"', async () => {
    mockFetch(() => page([apple, btc]))
    const scrolled: string[] = []
    Element.prototype.scrollIntoView = function () { scrolled.push(this.textContent ?? '') }
    render(<><GlobalSearch /><button type="button">Elsewhere</button></>)
    const input = screen.getByRole('combobox')
    fireEvent.keyDown(document.body, { key: '/' })
    expect(document.activeElement).toBe(input)
    type('a')
    await screen.findAllByRole('option')
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    expect(scrolled[scrolled.length - 1]).toContain('Bitcoin')
    act(() => screen.getByRole('button', { name: 'Elsewhere' }).focus())
    expect(screen.queryByRole('listbox')).toBeNull()
    delete (Element.prototype as Partial<Element>).scrollIntoView
  })

  it('offers working search terms when nothing matches', async () => {
    const fetchMock = mockFetch(() => page([]))
    render(<GlobalSearch />)
    type('zzz')
    fireEvent.click(await screen.findByRole('button', { name: 'Try USDINR' }))
    expect((screen.getByRole('combobox') as HTMLInputElement).value).toBe('USDINR')
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => String(url).includes('q=USDINR'))).toBe(true))
  })

  it('searches again after an error', async () => {
    let down = true
    mockFetch(() => down ? fail(503, 'Search is down') : ok({ items: [apple], next_cursor: null, query: 'app', master_size: 2, master_status: 'ok' }))
    render(<GlobalSearch onSelect={() => {}} />)
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'app' } })
    const again = await screen.findByRole('button', { name: 'Try again' })
    down = false
    fireEvent.click(again)
    expect(await screen.findByRole('option', { name: /Apple Inc/ })).toBeTruthy()
  })

  it('reports search errors', async () => {
    mockFetch(() => fail(400, 'Query too long.'))
    render(<GlobalSearch />)
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'q' } })
    expect((await screen.findByRole('alert')).textContent).toContain('Query too long.')
  })
})
