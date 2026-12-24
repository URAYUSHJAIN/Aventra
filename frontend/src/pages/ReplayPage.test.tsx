import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { fail, mockFetch, ok } from '../test/fetchMock'
import type { ReplayDay, ReplayDetail, ReplayList, ReplayReady, ReplayRule } from '../types/api'
import { ReplayPage } from './ReplayPage'

// Shapes only: these are not measurements.
const none = { days: 0, first_offset: null }
const base = (id: string, title: string): ReplayReady => ({
  id, group: 'act', instrument_id: 'FX:USDCHF', instrument_name: 'US Dollar / Swiss Franc', asset_class: 'forex', date: '2015-01-15', title, source: `https://example.org/${id}`, status: 'ok', reason: null, observation: '2015-01-15',
  before: { fixed_threshold: none, adaptive_limit: none, escalation: none, any: none }, chance: { fixed_threshold: 0, adaptive_limit: 0.1, escalation: 0.2, any: 0.32 }, chance_rows: 218,
})
const days = (signals: Record<number, ReplayRule[]>): ReplayDay[] => [-3, -2, -1, 0, 1].map((offset) => ({ date: `2015-01-${15 + offset}`, offset, score: offset === 0 ? 0.9 : 0.1, adaptive_limit: 0.4, escalation: 0.3, signals: signals[offset] ?? [] }))
const quiet = base('A01', 'Quiet before'), early = { ...base('S01', 'Signal before'), group: 'shock' as const, before: { ...quiet.before, any: { days: 1, first_offset: -2 } } }
const missing: ReplayDetail = { id: 'C01', group: 'census', instrument_id: 'FX:USDJPY', instrument_name: 'US Dollar / Yen', asset_class: 'forex', date: '2010-09-15', title: 'No data event', source: 'https://example.org/c', status: 'unavailable', reason: 'This instrument is not in the frozen research data.' }
const details: Record<string, ReplayDetail> = { A01: { ...quiet, days: days({ 0: ['fixed_threshold', 'adaptive_limit'] }) }, S01: { ...early, days: days({ [-2]: ['escalation'] }) }, C01: missing }
const rule = { events_with_signal_before: 1, events_with_signal_on_the_day: 1, expected_by_chance: 1.6, p_at_least: 0.9 }
const list: ReplayList = { generated_at: '2026-12-24T10:00:00Z', fixed_limit: 0.65, escalation_limit: 1, observations_before: 3, observations_after: 1, chance_method: 'Blocks.', limitations: ['Few events.'],
  summary: { events: 3, available: 2, rules: { fixed_threshold: rule, adaptive_limit: rule, escalation: rule, any: rule } }, events: [quiet, early, missing] }
const serve = (data = list) => mockFetch((url) => ok(url === '/api/event-replays' ? data : details[url.split('/').pop()!]))
const visit = async (query = '', data = list) => { window.history.replaceState(null, '', `/replay${query}`); const fetch = serve(data); render(<ReplayPage />); await screen.findByRole('combobox', { name: 'Event' }); return fetch }
const slider = () => screen.getByRole<HTMLInputElement>('slider', { name: 'Observation' })

afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); window.localStorage.clear(); window.history.replaceState(null, '', '/') })

describe('event replay', () => {
  it('says clearly that no signal came before the event and what the event day showed', async () => {
    await visit()
    expect(await screen.findByText('No signal came before this event.')).toBeTruthy()
    expect(screen.getByText(/None of the 3 observations.*The event day itself was flagged: above the fixed limit, above the adaptive limit/)).toBeTruthy()
    expect(screen.getByRole('link', { name: /Source/ }).getAttribute('href')).toBe('https://example.org/A01')
  })

  it('does not present an earlier signal as an announcement', async () => {
    await visit('?event=S01')
    expect(await screen.findByText(/A signal appeared on 1 of the 3 observations/)).toBeTruthy()
    expect(screen.getByText(/does not mean that it announced the event.*32 % of all periods/)).toBeTruthy()
  })

  it('shows the count over all events with the chance level, or says that it is not computed', async () => {
    await visit()
    expect(document.querySelector('.replay-summary')!.textContent).toMatch(/In 1 of 2 events a signal appeared.*By chance about 1\.6 would be expected/)
    cleanup()
    await visit('', { ...list, summary: { ...list.summary, rules: { ...list.summary.rules, any: { ...rule, expected_by_chance: null, p_at_least: null } } } })
    expect(document.querySelector('.replay-summary')!.textContent).toMatch(/by chance is not computed/)
  })

  it('steps with the slider and the buttons', async () => {
    await visit()
    await screen.findByText('No signal came before this event.')
    expect(slider().getAttribute('aria-valuetext')).toContain('3 observations before the event')
    expect(screen.getByRole('button', { name: 'Previous' })).toHaveProperty('disabled', true)
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(slider().value).toBe('1')
    fireEvent.change(slider(), { target: { value: '4' } })
    expect(slider().getAttribute('aria-valuetext')).toContain('1 observation after the event')
    fireEvent.click(screen.getByRole('button', { name: 'Event day' }))
    expect(slider().getAttribute('aria-valuetext')).toMatch(/^Event day.*Signal: above the fixed limit/)
    expect(screen.getByRole('img', { name: 'Score 0.90; fixed limit 0.65; adaptive limit 0.40' })).toBeTruthy()
  })

  it('plays to the end and stops; an earlier day does not start it again, and Play stays with reduced motion', async () => {
    window.localStorage.setItem('aventra-motion', 'on')
    window.dispatchEvent(new StorageEvent('storage', { key: 'aventra-motion' }))
    await visit()
    await screen.findByText('No signal came before this event.')
    vi.useFakeTimers()
    fireEvent.click(screen.getByRole('button', { name: 'Play' }))
    for (let i = 0; i < 6; i++) act(() => { vi.advanceTimersByTime(700) })
    expect(slider().value).toBe('4')
    expect(screen.getByRole('button', { name: 'Play' })).toBeTruthy()
    fireEvent.change(slider(), { target: { value: '1' } })
    act(() => { vi.advanceTimersByTime(2100) })
    expect(slider().value).toBe('1')
    act(() => { window.localStorage.setItem('aventra-motion', 'off'); window.dispatchEvent(new StorageEvent('storage', { key: 'aventra-motion' })) })
    expect(screen.getByRole('button', { name: 'Play' })).toBeTruthy()
    act(() => { vi.advanceTimersByTime(2100) })
    expect(slider().value).toBe('1')
  })

  it('changes the event, keeps it in the address and reports an unavailable one', async () => {
    await visit()
    fireEvent.change(screen.getByRole('combobox', { name: 'Event' }), { target: { value: 'C01' } })
    expect((await screen.findByText('No replay for this event.')).parentElement!.textContent).toContain('not in the frozen research data')
    expect(window.location.search).toBe('?event=C01')
    expect(screen.queryByRole('slider')).toBeNull()
  })

  it('shows an error with retry', async () => {
    mockFetch(() => fail(400, 'Not readable.'))
    render(<ReplayPage />)
    expect((await screen.findByRole('alert')).textContent).toContain('Not readable.')
    expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy()
  })
})
