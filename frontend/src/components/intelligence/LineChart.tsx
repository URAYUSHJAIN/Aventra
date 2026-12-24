import { memo, useId, useMemo, useState } from 'react'
import { fmtDate } from '../../utils/format'
import { useOptionalDayCursor } from '../adaptive/DayCursor'

// Dependency-free SVG line chart with an optional baseline band, highlighted points, a focused point and a crosshair with a readout.
// Inside a DayCursorProvider the crosshair is shared with the other charts of the workspace; elsewhere the chart keeps its own.
export interface ChartPoint { label: string; value: number | null; lower?: number | null; upper?: number | null; highlight?: boolean }
type Format = (value: number) => string

const W = 800
const PAD = 10
const NEAR_MOUSE = 10, NEAR_TOUCH = 22      // px around a marker that count as pointing at it
const known = (v: number | null | undefined): v is number => typeof v === 'number' && Number.isFinite(v)
const labelText = (label: string) => (/^\d{4}-\d{2}-\d{2}$/.test(label) ? fmtDate(label) : label)
const twoDigits: Format = (v) => v.toFixed(2)
const usualRange = (lower: string, upper: string) => `usual range ${lower} – ${upper}`

function geometry(points: ChartPoint[], H: number) {
  const values = points.flatMap((p) => [p.value, p.lower, p.upper]).filter(known)
  if (points.length < 2 || values.length === 0) return null
  const low = Math.min(...values), high = Math.max(...values), range = high - low || 1
  return { low, high, x: (i: number) => PAD + (i / (points.length - 1)) * (W - 2 * PAD), y: (v: number) => H - PAD - ((v - low) / range) * (H - 2 * PAD) }
}
type Geometry = NonNullable<ReturnType<typeof geometry>>

/** Everything that does not follow the pointer, so moving it never recomputes the paths. */
const Series = memo(function Series({ points, geo: { x, y }, H, focusIndex }: { points: ChartPoint[]; geo: Geometry; H: number; focusIndex: number }) {
  const gradient = `chart-fill-${useId().replace(/[^a-zA-Z0-9]/g, '')}`
  // One line per run of known values: a missing day is a gap, never a drawn value.
  const runs: Array<Array<readonly [number, number]>> = []
  points.forEach((p, i) => { if (!known(p.value)) return; const at = [x(i), y(p.value)] as const; if (i > 0 && known(points[i - 1].value)) runs[runs.length - 1].push(at); else runs.push([at]) })
  const lines = runs.map((run) => (run.length > 1 ? run : [run[0], run[0]]).map(([cx, cy]) => `${cx},${cy}`).join(' '))
  const area = runs.map((run, i) => (run.length > 1 ? `M ${run[0][0]},${H - PAD} L ${lines[i].replace(/ /g, ' L ')} L ${run[run.length - 1][0]},${H - PAD} Z` : '')).filter(Boolean).join(' ')
  const band = points.every((p) => known(p.lower) && known(p.upper))
    ? `M ${points.map((p, i) => `${x(i)},${y(p.upper as number)}`).join(' L ')} L ${[...points].reverse().map((p, i) => `${x(points.length - 1 - i)},${y(p.lower as number)}`).join(' L ')} Z` : null
  return <>
    <defs><linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1"><stop offset="0" className="chart-fill-top" /><stop offset="1" className="chart-fill-bottom" /></linearGradient></defs>
    {[0.25, 0.5, 0.75].map((f) => <line key={f} className="chart-grid" x1={0} x2={W} y1={H * f} y2={H * f} />)}
    {band && <path className="chart-band" d={band} />}
    {area && !band && <path d={area} fill={`url(#${gradient})`} />}
    {focusIndex >= 0 && <line className="chart-focus" x1={x(focusIndex)} x2={x(focusIndex)} y1={0} y2={H} />}
    {lines.map((line, i) => <polyline key={i} className="chart-series" points={line} strokeLinecap="round" />)}
    {points.map((p, i) => (p.highlight && known(p.value) ? <circle key={i} className={`chart-marker${i === focusIndex ? ' is-focus' : ''}`} cx={x(i)} cy={y(p.value)} r={i === focusIndex ? 7 : 5} /> : null))}
  </>
})

/** `highlightText` names what a highlighted point means, `rangeText` what the shaded band means. `onSelect` receives the label of a highlighted point that was clicked or chosen with Enter. */
export function LineChart({ points, ariaLabel, format = twoDigits, bandLabel, focusLabel, height = 220, compact = false, highlightText = 'flagged', rangeText = usualRange, onSelect }:
  { points: ChartPoint[]; ariaLabel: string; format?: Format; bandLabel?: string; focusLabel?: string; height?: number; compact?: boolean; highlightText?: string; rangeText?: (lower: string, upper: string) => string; onSelect?: (label: string) => void }) {
  const shared = useOptionalDayCursor()
  const [own, setOwn] = useState<{ hover: string | null; pinned: string | null }>({ hover: null, pinned: null })
  const [onMarker, setOnMarker] = useState(false)
  const geo = useMemo(() => geometry(points, height), [points, height])
  if (!geo) return <p className="empty-note">Not enough data to draw this chart.</p>
  const H = height, last = points.length - 1, { x, y, low, high } = geo
  const banded = points.every((p) => known(p.lower) && known(p.upper))
  const caption = !compact && <figcaption className="chart-caption"><span>{labelText(points[0].label)}</span><span>{format(low)} – {format(high)}{banded && bandLabel ? ` · shaded: ${bandLabel}` : ''}</span><span>{labelText(points[last].label)}</span></figcaption>
  const focusIndex = focusLabel ? points.findIndex((p) => p.label === focusLabel) : -1
  if (compact) return <figure className="line-chart is-compact"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={ariaLabel}><Series points={points} geo={geo} H={H} focusIndex={focusIndex} /></svg></figure>

  const hover = (label: string | null) => (shared ? shared.setHover(label) : setOwn((o) => (o.hover === label ? o : { ...o, hover: label })))
  const pin = (label: string | null) => (shared ? shared.setReplay(label) : setOwn((o) => ({ ...o, pinned: label })))
  const active = shared ? shared.date : own.hover ?? own.pinned
  const cursor = active === null ? -1 : points.findIndex((p) => p.label === active)
  const shownIndex = cursor >= 0 ? cursor : active === null ? (focusIndex >= 0 ? focusIndex : last) : -1
  const shown = shownIndex >= 0 ? points[shownIndex] : null
  const range = shown && banded ? ` · ${rangeText(format(shown.lower as number), format(shown.upper as number))}` : ''
  const reading = !shown ? null : `${known(shown.value) ? format(shown.value) : 'no value'}${range}${shown.highlight ? ` · ${highlightText}` : ''}`

  /** The marker under the pointer, or else the day at its horizontal position. */
  const pick = (event: React.PointerEvent | React.MouseEvent) => {
    const box = event.currentTarget.getBoundingClientRect(), scale = (box.width || W) / W, px = event.clientX - box.left, py = event.clientY - box.top
    let marker = -1, distance = 'pointerType' in event.nativeEvent && event.nativeEvent.pointerType === 'touch' ? NEAR_TOUCH : NEAR_MOUSE
    points.forEach((p, i) => { if (!p.highlight || !known(p.value)) return; const gap = Math.hypot(x(i) * scale - px, y(p.value) * scale - py); if (gap < distance) { marker = i; distance = gap } })
    const index = marker >= 0 ? marker : Math.min(last, Math.max(0, Math.round(((px / scale - PAD) / (W - 2 * PAD)) * last)))
    return { label: points[index].label, marker: marker >= 0 }
  }
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') { if (shared) shared.reset(); else setOwn({ hover: null, pinned: null }); return }
    if (event.key === 'Enter') { if (shown?.highlight && onSelect) { event.preventDefault(); onSelect(shown.label) } return }
    const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -20, PageUp: 20, Home: -last, End: last }[event.key]
    if (step === undefined) return
    event.preventDefault()
    hover(null)
    pin(points[Math.min(last, Math.max(0, (shownIndex < 0 ? last : shownIndex) + step))].label)
  }
  return <figure className="line-chart">
    <p className="chart-readout" aria-hidden="true">{shown ? <><b>{labelText(shown.label)}</b> <span>{reading}</span></> : <span>{labelText(active ?? '')} is outside this chart</span>}</p>
    <div className={`chart-plot${onMarker && onSelect ? ' is-selectable' : ''}`} role="slider" tabIndex={0} aria-label={ariaLabel} aria-valuemin={1} aria-valuemax={points.length} aria-valuenow={(shownIndex < 0 ? last : shownIndex) + 1}
      aria-valuetext={shown ? `${labelText(shown.label)}. ${reading}${shown.highlight && onSelect ? '. Press Enter to show this day in the panels.' : ''}` : `${labelText(active ?? '')} is outside this chart`} onKeyDown={onKeyDown}
      onPointerMove={(e) => { const at = pick(e); setOnMarker(at.marker); hover(at.label) }} onPointerLeave={() => { setOnMarker(false); hover(null) }}
      onClick={(e) => { const at = pick(e); if (at.marker && onSelect) onSelect(at.label); else pin(at.label) }}>
      <svg viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
        <Series points={points} geo={geo} H={H} focusIndex={focusIndex} />
        {cursor >= 0 && <><line className="chart-cursor" x1={x(cursor)} x2={x(cursor)} y1={0} y2={H} />{known(points[cursor].value) && <circle className="chart-cursor-dot" cx={x(cursor)} cy={y(points[cursor].value as number)} r={5} />}</>}
      </svg>
    </div>
    {caption}
  </figure>
}
