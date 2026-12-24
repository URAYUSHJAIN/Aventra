import type { AdaptiveDay, MapRegion } from '../types/api'
import { fmtDate } from './format'

/** The fields of an adaptive.series entry that the map needs. */
export type AdaptivePoint = Pick<AdaptiveDay, 'date' | 'x' | 'y' | 'outside'>
/** `days` counts observations, not calendar days. `openStart`: the run already covers the first day of the window, so it may be longer. */
export interface OutsideRun { days: number; since: string; openStart: boolean }

const isOutside = (d: AdaptivePoint) => d.outside === true && d.x !== null && d.y !== null

/** Consecutive observations outside the normal region, up to and including `day`. Null when that day is inside, has no map position or is not in the series. */
export function outsideRun(series: readonly AdaptivePoint[], day: string): OutsideRun | null {
  const end = series.findIndex((d) => d.date === day)
  let start = end
  while (start >= 0 && isOutside(series[start])) start -= 1
  return start === end ? null : { days: end - start, since: series[start + 1].date, openStart: start < 0 }
}

/** False when the series skips calendar days (weekends, holidays), so a run must be worded as observations. */
export function isDailySeries(series: readonly AdaptivePoint[]): boolean {
  return series.every((d, i) => i === 0 || Date.parse(d.date) - Date.parse(series[i - 1].date) <= 86_400_000)
}

/** "outside the normal region for 20 days in a row, since Dec 03, 2026". A position on the map, not an alert. */
export function outsideRunText(series: readonly AdaptivePoint[], run: OutsideRun): string {
  if (run.days === 1 && !run.openStart) return 'outside the normal region, for the first day'
  const unit = isDailySeries(series) ? 'day' : 'observation'
  return `outside the normal region for ${run.openStart ? 'at least ' : ''}${run.days} ${unit}${run.days === 1 ? '' : 's'} in a row, since ${fmtDate(run.since)}`
}

/** A day in tunnel coordinates: the region has radius 1 around the time axis; `index` is its place in the series. */
export interface TunnelPoint { index: number; date: string; x: number; y: number; z: number; outside: boolean; signal: boolean }
export const TUNNEL_LENGTH = 10

/** Oldest day at +z, newest at −z. A day without a position is null: the path breaks there and is never interpolated. */
export function tunnelPoints(series: readonly AdaptiveDay[], region: MapRegion): Array<TunnelPoint | null> {
  const span = Math.max(1, series.length - 1)
  return series.map((d, index) => (d.x === null || d.y === null ? null : {
    index, date: d.date, x: (d.x - region.cx) / (region.rx || 1), y: (d.y - region.cy) / (region.ry || 1), z: TUNNEL_LENGTH / 2 - (TUNNEL_LENGTH * index) / span,
    outside: d.outside === true, signal: d.triggers.length > 0,
  }))
}

/** Which days raised a signal, how many of them lie inside the normal region, and how many cannot be drawn. Signals have their own limits, so all of this happens. */
export function signalPlaces(series: readonly AdaptiveDay[]): { total: number; inside: number; unplaced: number } {
  const signals = series.filter((d) => d.triggers.length > 0), placed = signals.filter((d) => d.x !== null && d.y !== null)
  return { total: placed.length, inside: placed.filter((d) => d.outside !== true).length, unplaced: signals.length - placed.length }
}
