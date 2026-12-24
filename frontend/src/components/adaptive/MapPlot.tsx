import { useEffect, useId, useMemo, useState } from 'react'
import type { MapRegion } from '../../types/api'
import { useFirstVisible } from '../../hooks/useFirstVisible'

export interface MapDay { date: string; x: number | null; y: number | null; outside: boolean | null }
type Placed = MapDay & { x: number; y: number }
const W = 360, H = 280, PAD = 14
const placed = (d: MapDay): d is Placed => d.x !== null && d.y !== null

// The behaviour map: the ellipse is where this asset usually is, the line is the last days. Shared by the panel (with every day and a pointer) and the alert card.
export function MapPlot({ days, region, path, marker, label, onHover, drawKey }: { days: MapDay[]; region: MapRegion; path: MapDay[]; marker: MapDay | null; label: string; onHover?: (date: string | null) => void; drawKey: string }) {
  const [ref, seen] = useFirstVisible<SVGSVGElement>()
  const [drawn, setDrawn] = useState<string | null>(null)      // the path draws itself once per selected day, never during replay
  useEffect(() => {
    if (!seen) return
    const timer = setTimeout(() => setDrawn(drawKey), 1200)
    return () => clearTimeout(timer)
  }, [seen, drawKey])
  const clip = useId().replace(/:/g, '')
  const { sx, sy, scaleX, scaleY } = useMemo(() => {
    const all = [...days, ...path].filter(placed)
    const xs = [region.cx - region.rx, region.cx + region.rx, ...all.map((d) => d.x)], ys = [region.cy - region.ry, region.cy + region.ry, ...all.map((d) => d.y)]
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys)
    const kx = (W - 2 * PAD) / (x1 - x0 || 1), ky = (H - 2 * PAD) / (y1 - y0 || 1)
    return { sx: (v: number) => PAD + (v - x0) * kx, sy: (v: number) => H - PAD - (v - y0) * ky, scaleX: kx, scaleY: ky }
  }, [days, path, region])
  const background = days.filter(placed), trail = path.filter(placed)
  const nearest = (event: React.PointerEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect(), px = ((event.clientX - box.left) / (box.width || 1)) * W, py = ((event.clientY - box.top) / (box.height || 1)) * H
    let best: Placed | null = null, distance = 18
    for (const d of background) { const gap = Math.hypot(sx(d.x) - px, sy(d.y) - py); if (gap < distance) { best = d; distance = gap } }
    onHover?.(best?.date ?? null)
  }
  return <svg ref={ref} viewBox={`0 0 ${W} ${H}`} className={`map-plot${seen ? ' is-seen' : ''}`} role="img" aria-label={label} onPointerMove={onHover ? nearest : undefined} onPointerLeave={onHover ? () => onHover(null) : undefined}>
    <defs><clipPath id={clip}><rect width={W} height={H} rx="10" /></clipPath></defs>
    <g clipPath={`url(#${clip})`}>
      <line className="chart-grid" x1={sx(region.cx)} x2={sx(region.cx)} y1={0} y2={H} /><line className="chart-grid" x1={0} x2={W} y1={sy(region.cy)} y2={sy(region.cy)} />
      <ellipse className="map-region" cx={sx(region.cx)} cy={sy(region.cy)} rx={region.rx * scaleX} ry={region.ry * scaleY} />
      {background.map((d) => <circle key={d.date} className={`map-day${d.outside ? ' is-outside' : ''}`} cx={sx(d.x)} cy={sy(d.y)} r={2} />)}
      <g key={drawKey} className={`map-trail${drawn === drawKey ? '' : ' is-drawing'}`}>{trail.slice(1).map((d, i) => { const from = trail[i], strength = (i + 2) / trail.length; return <line key={d.date} style={{ '--i': i, '--o': 0.2 + 0.8 * strength } as React.CSSProperties} x1={sx(from.x)} y1={sy(from.y)} x2={sx(d.x)} y2={sy(d.y)} /> })}</g>
      {trail.slice(0, -1).map((d, i) => <circle key={d.date} className="map-step" cx={sx(d.x)} cy={sy(d.y)} r={2.6} style={{ opacity: 0.35 + 0.65 * ((i + 1) / trail.length) }} />)}
      {marker && placed(marker) && <g className={`map-marker${marker.outside ? ' is-outside' : ''}`}><circle key={drawKey} className="map-pulse" cx={sx(marker.x)} cy={sy(marker.y)} r={7} /><circle className="map-now" cx={sx(marker.x)} cy={sy(marker.y)} r={6} /></g>}
    </g>
  </svg>
}
