import { describe, expect, it } from 'vitest'
import { adaptive } from '../test/fixtures/adaptive'
import type { AdaptiveDay } from '../types/api'
import { fmtDate } from './format'
import { isDailySeries, outsideRun, outsideRunText, signalPlaces, tunnelPoints, TUNNEL_LENGTH } from './trajectory'

const base = adaptive.series[0]
const day = (date: string, outside: boolean | null, over: Partial<AdaptiveDay> = {}): AdaptiveDay => ({ ...base, date, x: outside === null ? null : 1, y: outside === null ? null : 1, outside, triggers: [], ...over })

describe('outsideRun', () => {
  const series = [day('2026-12-01', true), day('2026-12-02', false), day('2026-12-03', true), day('2026-12-04', true), day('2026-12-05', null), day('2026-12-06', true)]

  it('counts back to the first day of the run and ignores later days', () => {
    expect(outsideRun(series, '2026-12-04')).toEqual({ days: 2, since: '2026-12-03', openStart: false })
    expect(outsideRun(series, '2026-12-03')).toEqual({ days: 1, since: '2026-12-03', openStart: false })
  })
  it('is null inside the region, without a position, for an unknown day and for no days', () => {
    expect(outsideRun(series, '2026-12-02')).toBeNull()
    expect(outsideRun(series, '2026-12-05')).toBeNull()
    expect(outsideRun(series, '2025-01-01')).toBeNull()
    expect(outsideRun([], '2026-12-02')).toBeNull()
  })
  it('ends at a day with a missing input', () => {
    expect(outsideRun(series, '2026-12-06')).toEqual({ days: 1, since: '2026-12-06', openStart: false })
    expect(outsideRun([day('2026-12-01', true, { y: null }), day('2026-12-02', true)], '2026-12-02')?.days).toBe(1)
  })
  it('says "at least" when the run already covers the first day of the window', () => {
    const run = outsideRun(series, '2026-12-01')!
    expect(run).toEqual({ days: 1, since: '2026-12-01', openStart: true })
    expect(outsideRunText(series, run)).toBe(`outside the normal region for at least 1 day in a row, since ${fmtDate('2026-12-01')}`)
  })
  it('words a run as observations when the asset does not trade every day', () => {
    const daily = series.slice(1, 4), weekdays = [day('2026-12-03', false), day('2026-12-04', true), day('2026-12-07', true)]
    expect(isDailySeries(daily)).toBe(true)
    expect(outsideRunText(daily, outsideRun(daily, '2026-12-04')!)).toBe(`outside the normal region for 2 days in a row, since ${fmtDate('2026-12-03')}`)
    expect(isDailySeries(weekdays)).toBe(false)
    expect(outsideRunText(weekdays, outsideRun(weekdays, '2026-12-07')!)).toBe(`outside the normal region for 2 observations in a row, since ${fmtDate('2026-12-04')}`)
  })
  it('does not call a run an alert', () => {
    expect(outsideRunText(series, outsideRun(series, '2026-12-04')!)).not.toMatch(/alert|signal|anomal/i)
  })
})

describe('tunnelPoints', () => {
  const region = { cx: 1, cy: -1, rx: 4, ry: 2, share: 0.95 }

  it('puts the region on radius 1 and the days in time order along the axis', () => {
    const points = tunnelPoints([day('2026-12-01', false, { x: 1, y: -1 }), day('2026-12-02', false, { x: 5, y: -1 }), day('2026-12-03', true, { x: 1, y: 3 })], region)
    expect(points.map((p) => [p!.x, p!.y, p!.z])).toEqual([[0, 0, TUNNEL_LENGTH / 2], [1, 0, 0], [0, 2, -TUNNEL_LENGTH / 2]])
  })
  it('leaves a gap for a day without a position and keeps the time of the others', () => {
    const points = tunnelPoints([day('2026-12-01', false), day('2026-12-02', null), day('2026-12-03', false)], region)
    expect(points[1]).toBeNull()
    expect(points[2]!.z).toBe(-TUNNEL_LENGTH / 2)
  })
  it('counts the days with a signal: inside the region, and without a place on the map', () => {
    const series = [day('2026-12-01', false, { triggers: ['escalation'] }), day('2026-12-02', true, { triggers: ['adaptive_limit'] }), day('2026-12-03', true), day('2026-12-04', null, { triggers: ['escalation'] })]
    expect(signalPlaces(series)).toEqual({ total: 2, inside: 1, unplaced: 1 })
  })
})
