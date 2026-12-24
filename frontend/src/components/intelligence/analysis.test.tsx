import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { IntelligencePage } from '../../pages/IntelligencePage'
import { ALERT_ONLY_DAY, demoWithAdaptive } from '../../test/fixtures/adaptive'
import { mockFetch, ok } from '../../test/fetchMock'
import type { AdaptiveReady, AlertTrigger, Intelligence, TriggerName } from '../../types/api'
import { fmtDate } from '../../utils/format'
import { triggerLabel } from '../adaptive/DayPicker'
import { AnalysisSkeleton } from '../common/Skeleton'

const fold = (id: string) => document.getElementById(id) as HTMLDetailsElement
const visit = (query: string) => window.history.replaceState(null, '', `/intelligence?${query}`)
const verdict = () => screen.findByRole('region', { name: /^Verdict for/ })
const named = (id: string, name: string, runId = `run-${id}`): Intelligence => { const data = demoWithAdaptive(); return { ...data, instrument_id: id, run_id: runId, asset: { ...data.asset, instrument_id: id, name } } }
const never = () => new Promise<never>(() => {})
const pending = (previous_result: Intelligence | null) => ({ status: 202, body: { success: true, data: { status: 'running', instrument_id: 'TEST:A', job: { id: 7, status: 'running' }, previous_result } } })

beforeEach(() => { Element.prototype.scrollIntoView = vi.fn() })
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); Reflect.deleteProperty(Element.prototype, 'scrollIntoView'); window.history.replaceState(null, '', '/') })

describe('answer first and folded sections', () => {
  it('puts the verdict before the tabs and hides the page introduction', async () => {
    visit('id=TEST:DEMO'); mockFetch(() => ok(demoWithAdaptive()))
    render(<IntelligencePage />)
    const answer = await verdict()
    expect(answer.compareDocumentPosition(screen.getByRole('navigation', { name: 'Analysis sections' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByRole('heading', { level: 1 }).className).toBe('sr-only')
    expect(document.querySelectorAll('.fold[open]')).toHaveLength(0)
    for (const line of document.querySelectorAll('.fold-line')) expect(line.textContent).not.toBe('')
  })

  it('opens the section a link points to, from the address and later', async () => {
    visit('id=TEST:DEMO#risk'); mockFetch(() => ok(demoWithAdaptive()))
    render(<IntelligencePage />)
    await verdict()
    await vi.waitFor(() => expect(fold('risk').open).toBe(true))
    expect(fold('evidence').open).toBe(false)
    act(() => { window.history.replaceState(null, '', '#evidence'); window.dispatchEvent(new Event('hashchange')) })
    expect(fold('evidence').open).toBe(true)
    fireEvent.click(within(fold('risk')).getByRole('heading', { name: 'Risk' }))
    expect(fold('risk').open).toBe(false)
  })

  it('opens a section from its tab and from the phone list, and marks it at once', async () => {
    visit('id=TEST:DEMO'); mockFetch(() => ok(demoWithAdaptive()))
    render(<IntelligencePage />)
    await verdict()
    const tabs = within(screen.getByRole('navigation', { name: 'Analysis sections' }))
    fireEvent.click(tabs.getByRole('link', { name: 'News' }))
    expect(fold('news').open).toBe(true)
    expect(tabs.getByRole('link', { name: 'News' }).getAttribute('aria-current')).toBe('true')
    await vi.waitFor(() => expect(window.location.hash).toBe('#news'))      // the link itself moves the address a moment later
    fireEvent.change(tabs.getByRole('combobox', { name: 'Jump to' }), { target: { value: 'evidence' } })
    expect(fold('evidence').open).toBe(true)
    expect(tabs.getByRole('link', { name: 'Evidence' }).getAttribute('aria-current')).toBe('true')
    expect(window.location.hash).toBe('#evidence')
  })

  it('opens every section for printing and restores the page afterwards', async () => {
    visit('id=TEST:DEMO'); mockFetch(() => ok(demoWithAdaptive()))
    render(<IntelligencePage />)
    await verdict()
    act(() => { window.dispatchEvent(new Event('beforeprint')) })
    expect(document.querySelectorAll('.fold:not([open])')).toHaveLength(0)
    act(() => { window.dispatchEvent(new Event('afterprint')) })
    expect([...document.querySelectorAll('.fold[open]')].map((e) => e.id)).toEqual([])
  })
})

describe('switching', () => {
  it('never shows the first instrument while the second one loads', async () => {
    visit('id=TEST:A')
    mockFetch((url) => (url.includes('/api/intelligence/TEST%3AA') ? ok(named('TEST:A', 'Asset A')) : url.includes('q=') ? ok({ items: [{ instrument_id: 'TEST:B', symbol: 'B', name: 'Asset B', asset_class: 'equity', exchange: null, country: null, currency: null, timezone: null, status: 'active', capabilities: null }], next_cursor: null, query: 'b', master_size: 1, master_status: 'ok' }) : never()))
    render(<IntelligencePage />)
    expect(await screen.findByRole('heading', { name: 'Asset A' })).toBeTruthy()
    fireEvent.change(screen.getAllByRole('combobox')[0], { target: { value: 'asset b' } })
    fireEvent.click(await screen.findByRole('option', { name: /Asset B/ }, { timeout: 3000 }))
    expect(screen.queryByText('Asset A')).toBeNull()
    expect(screen.queryByRole('region', { name: /^Verdict for/ })).toBeNull()
    expect(screen.getByRole('status').textContent).toMatch(/Loading analysis/)
    expect(new URLSearchParams(window.location.search).get('id')).toBe('TEST:B')
  })

  it('keeps the panels mounted when the day changes', async () => {
    const data = demoWithAdaptive()
    visit('id=TEST:DEMO'); mockFetch(() => ok(data))
    render(<IntelligencePage />)
    await verdict()
    const panels = ['limit', 'map', 'news', 'risk'].map((id) => document.getElementById(id))
    fireEvent.click(within(fold('news')).getByRole('heading', { name: 'News' }))
    fireEvent.click(within(screen.getByRole('group', { name: 'Day shown in the panels' })).getByRole('button', { name: new RegExp(fmtDate(data.events[0].trading_date)) }))
    expect(['limit', 'map', 'news', 'risk'].map((id) => document.getElementById(id))).toEqual(panels)
    panels.forEach((panel) => expect(panel?.isConnected).toBe(true))
    expect(fold('news').open).toBe(true)
  })

  it('shows the stored result at once while a new analysis runs, then says what changed', async () => {
    visit('id=TEST:A')
    const before = named('TEST:A', 'Asset A', 'run-1'), after = named('TEST:A', 'Asset A', 'run-2')
    after.current_assessment.risk.score = before.current_assessment.risk.score + 7
    let finish!: (job: { body: unknown }) => void
    let answers = 0
    mockFetch((url) => (url.includes('/jobs/') ? new Promise((resolve) => { finish = resolve }) : answers++ === 0 ? pending(before) : ok(after)))
    render(<IntelligencePage />)
    expect((await screen.findByText(/^Showing the result of/)).textContent).toMatch(/a new analysis is running\.$/)
    expect(await verdict()).toBeTruthy()
    await vi.waitFor(() => expect(finish).toBeTruthy(), { timeout: 5000 })
    await act(async () => { finish(ok({ id: 7, status: 'succeeded' })) })
    expect((await screen.findByText(/^New analysis finished\./)).textContent).toBe('New analysis finished. Changed: risk score.')
    expect(document.querySelectorAll('.value-changed')).toHaveLength(1)
    expect(document.querySelector('.value-changed')?.textContent).toContain(`was ${Math.round(before.current_assessment.risk.score)}`)
  }, 10_000)
})

describe('day chips', () => {
  it.each<[TriggerName[], string]>([[['escalation'], 'build-up'], [['escalation', 'adaptive_limit'], 'over its own limit'], [['adaptive_limit', 'fixed_threshold'], '0.65 limit'], [['deviation_consensus'], 'unusual mix']])('names %j as "%s"', (triggers, label) => expect(triggerLabel(triggers, 0.65)).toBe(label))

  it('shows the reason on the chip and one explaining line on a day without stored details', async () => {
    const data = demoWithAdaptive((b) => ({ ...b, alerts: b.alerts }))
    const own = (data.adaptive as AdaptiveReady).alerts.find((a) => a.trading_date === ALERT_ONLY_DAY)!
    own.triggers = [{ name: 'escalation', label: 'Build-up over several sessions' } as AlertTrigger]
    visit('id=TEST:DEMO'); mockFetch(() => ok(data))
    render(<IntelligencePage />)
    await verdict()
    fireEvent.click(screen.getByRole('button', { name: /build-up$/ }))
    expect(screen.getAllByText(/are not computed for this day/)).toHaveLength(1)
    for (const id of ['risk', 'correlation', 'evidence']) expect(document.getElementById(id)?.closest('details')).toBeNull()
    expect(screen.queryByText(/additional signal$/i)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Show the latest day' }))
    expect(fold('risk').tagName).toBe('DETAILS')
  })

  it('folds older alert days and moves the focus to the first one it reveals', async () => {
    const data = demoWithAdaptive(), block = data.adaptive as AdaptiveReady
    block.alerts = ['2026-06-01', '2026-06-02', '2026-06-03', '2026-06-04', '2026-06-05', '2026-06-08'].map((trading_date) => ({ ...block.alerts[0], alert_id: trading_date, trading_date, event_id: null }))
    visit('id=TEST:DEMO'); mockFetch(() => ok(data))
    render(<IntelligencePage />)
    await verdict()
    const picker = within(screen.getByRole('group', { name: 'Day shown in the panels' }))
    const total = 7      // six alerts and the flagged event
    fireEvent.click(picker.getByRole('button', { name: `${total - 3} more alert days` }))
    expect(picker.getAllByRole('button')).toHaveLength(total + 1)
    await vi.waitFor(() => expect(document.activeElement).toBe(picker.getAllByRole('button')[4]))
  })
})

describe('AnalysisSkeleton', () => {
  it('announces the wait at once and draws the shape only after 200 ms', () => {
    vi.useFakeTimers()
    const { container } = render(<AnalysisSkeleton name="Bitcoin" label="Loading analysis…" />)
    expect(screen.getByRole('status').textContent).toContain('Loading analysis…')
    expect(container.querySelector('.sk-block')).toBeNull()
    act(() => { vi.advanceTimersByTime(200) })
    expect(container.querySelector('.sk-block')).toBeTruthy()
    expect(screen.getByText('Bitcoin')).toBeTruthy()
  })
})
