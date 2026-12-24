import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { fail, mockFetch, ok } from '../../test/fetchMock'
import { capture, demoWithAdaptive, finishedCapture, orderbookInfo } from '../../test/fixtures/adaptive'
import type { OrderbookCapture } from '../../types/api'
import { OrderBookPanel } from './OrderBookPanel'
import { ReportActions } from './ReportActions'

type Poll = OrderbookCapture | 'down'
/** Starts a capture; each poll gets the next answer, the last one repeats. */
async function start(polls: Poll[]) {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  let n = 0
  mockFetch((url, init) => {
    if (init?.method === 'POST') return { status: 202, body: { success: true, data: capture } }
    if (!url.includes('/captures/')) return ok(orderbookInfo)
    const answer = polls[Math.min(n++, polls.length - 1)]
    return answer === 'down' ? fail(400, 'down') : ok(answer)
  })
  render(<OrderBookPanel instrumentId="CRYPTO:ETH-USDT" />)
  fireEvent.click(await screen.findByRole('button', { name: /Start 30-second capture/ }))
}
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })
const bar = () => screen.getByRole('progressbar', { name: 'Capture progress' })

afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals() })

describe('order-book capture', () => {
  it('counts down on the button and keeps a figure in place when its value changes', async () => {
    const next = { ...capture, elapsed: 20, latest: { ...capture.latest!, spread_bps: 0.123 } }
    await start([capture, next])
    expect((await screen.findByRole('button', { name: 'Capturing… 18 s left' }) as HTMLButtonElement).disabled).toBe(true)
    const figure = screen.getByText('0.066 bp')
    await wait(1_100)
    expect(screen.getByRole('button', { name: 'Capturing… 10 s left' })).toBeTruthy()
    expect(figure.textContent).toBe('0.123 bp')      // the same element: nothing is mounted again, so nothing flashes
  })

  it('says "Reconnecting" from the second failed poll until an answer arrives', async () => {
    await start([capture, 'down', 'down', capture])
    await screen.findByText('Capturing')
    await wait(1_100)
    expect(screen.getByText('Capturing')).toBeTruthy()
    await wait(1_000)
    expect(screen.getByText('Reconnecting')).toBeTruthy()
    await wait(1_000)
    expect(screen.getByText('Capturing')).toBeTruthy()
  })

  it('fills the bar at the end, and leaves it where an early stop happened with the reason', async () => {
    await start([{ ...finishedCapture, elapsed: 29.6 }])
    expect(await screen.findByText('Finished')).toBeTruthy()
    expect(bar().getAttribute('aria-valuenow')).toBe('30')
    expect(screen.getByRole('button', { name: /Start 30-second capture/ })).toBeTruthy()
    cleanup(); vi.useRealTimers()
    await start([{ ...finishedCapture, status: 'partial', elapsed: 11, reason: 'A message gap ended the capture.' }])
    expect(await screen.findByText('Stopped early')).toBeTruthy()
    expect(bar().getAttribute('aria-valuenow')).toBe('11')
    expect(screen.getByText('A message gap ended the capture.')).toBeTruthy()
  })

  it('calls the cancel-to-fill figure approximate', async () => {
    mockFetch(() => ok({ ...orderbookInfo, last_capture: finishedCapture }))
    render(<OrderBookPanel instrumentId="CRYPTO:ETH-USDT" />)
    expect((await screen.findByText(/^Cancelled per traded/)).textContent).toContain('approximate')
    expect(screen.getByText(/too high or too low/)).toBeTruthy()
    expect(screen.queryByRole('progressbar')).toBeNull()      // an earlier capture has no progress
  })
})

describe('report actions', () => {
  const data = demoWithAdaptive(), alert = data.adaptive!.status === 'ok' ? data.adaptive!.alerts[1] : null

  it('says that the download started, and copies the link to the day', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: () => undefined }))
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    render(<ReportActions data={data} alert={alert!} assessment={null} />)
    fireEvent.click(screen.getByRole('button', { name: 'Download JSON' }))
    expect(screen.getByRole('button', { name: 'Download started' })).toBeTruthy()
    expect(screen.getByText('Download started.')).toBeTruthy()
    await wait(2_100)
    expect(screen.getByRole('button', { name: 'Download JSON' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Copy link to this day' }))
    await screen.findByText('Copied.')
    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/intelligence?id=${encodeURIComponent(alert!.instrument_id)}&day=${alert!.trading_date}`)
  })
})
