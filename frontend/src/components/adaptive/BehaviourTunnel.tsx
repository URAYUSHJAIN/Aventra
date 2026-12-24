import { useEffect, useMemo, useRef } from 'react'
import type { AdaptiveDay, MapRegion } from '../../types/api'
import { useReducedMotion } from '../../hooks/useReducedMotion'
import { fmtDate } from '../../utils/format'
import { signalPlaces, tunnelPoints } from '../../utils/trajectory'
import { createTunnelScene, type TunnelPose, type TunnelScene } from './tunnelScene'

const TURN_MS = 700, REACH = 18, MAX_DPR = 1.75
const START: TunnelPose = { yaw: 0, pitch: 0, turn: 0 }, SIDE = { yaw: 72, pitch: 12 }
const clamp = (v: number, low: number, high: number) => Math.min(high, Math.max(low, v))
/** Close to the --ease token: a quick start and a soft end. */
const ease = (t: number) => 1 - (1 - t) ** 3

function signalText({ total, inside, unplaced }: ReturnType<typeof signalPlaces>) {
  const missing = unplaced === 0 ? '' : ` ${unplaced} ${total > 0 ? 'more ' : ''}${unplaced === 1 ? 'day' : 'days'} raised a signal but ${unplaced === 1 ? 'has' : 'have'} no position on the map.`
  if (total === 0) return missing.trim() || 'No day in this window raised a signal.'
  const why = 'Signals have their own limits, so this picture does not decide them.'
  if (total === 1) return `The one day that raised a signal lies ${inside ? 'inside' : 'outside'} the tube.${missing} ${why}`
  return `${inside === 0 ? 'None' : inside} of the ${total} days that raised a signal ${inside === 1 ? 'lies' : 'lie'} inside the tube.${missing} ${why}`
}

/**
 * The behaviour map with time as the third axis. It opens as the map (seen from the end) and turns once to the side; `leaving` turns it back.
 * Loaded on demand. `onFail` is called when WebGL is missing or lost, and the caller shows the map again.
 */
export function BehaviourTunnel({ series, region, axes, day, progress, leaving, onHover, onPick, onLeft, onFail }: {
  series: AdaptiveDay[]; region: MapRegion; axes: [string, string]; day: string; progress: string; leaving: boolean
  onHover: (date: string | null) => void; onPick: (date: string) => void; onLeft: () => void; onFail: () => void
}) {
  const reduced = useReducedMotion()
  const box = useRef<HTMLDivElement>(null), oldest = useRef<HTMLSpanElement>(null), newest = useRef<HTMLSpanElement>(null)
  const scene = useRef<TunnelScene | null>(null), pose = useRef<TunnelPose>({ ...START }), side = useRef({ ...SIDE }), frame = useRef(0)
  const points = useMemo(() => tunnelPoints(series, region), [series, region])
  const signals = useMemo(() => signalPlaces(series), [series])
  const latest = useRef({ onHover, onPick, onLeft, onFail, reduced, leaving })
  latest.current = { onHover, onPick, onLeft, onFail, reduced, leaving }

  const draw = () => {
    const current = scene.current, wrap = box.current
    if (!current || !wrap) return      // a frame can still arrive between leaving the page and the clean-up
    current.render(pose.current)
    const half = (oldest.current?.offsetWidth ?? 0) / 2, at = current.ends(half), shown = String(pose.current.turn)
    for (const [label, end] of [[oldest.current, at.oldest], [newest.current, at.newest]] as const) {
      if (!label) continue
      label.style.opacity = shown
      label.style.transform = `translate(${end.x - half}px, ${end.y + 6}px)`
    }
    wrap.dataset.calls = String(current.drawCalls)
  }
  const request = () => { if (!frame.current) frame.current = requestAnimationFrame(() => { frame.current = 0; draw() }) }
  const actions = useRef({ draw, request })
  actions.current = { draw, request }

  useEffect(() => {
    const wrap = box.current
    if (!wrap) return
    const canvas = document.createElement('canvas')      // a new canvas per mount: a released WebGL context cannot be used again
    canvas.setAttribute('aria-hidden', 'true')
    wrap.prepend(canvas)
    try { scene.current = createTunnelScene(canvas, points) } catch { canvas.remove(); latest.current.onFail(); return }
    const lost = (event: Event) => { event.preventDefault(); latest.current.onFail() }
    canvas.addEventListener('webglcontextlost', lost)
    const resize = () => { scene.current?.resize(Math.max(1, wrap.clientWidth), Math.max(1, wrap.clientHeight), Math.min(window.devicePixelRatio || 1, MAX_DPR)); actions.current.request() }
    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(wrap)
    return () => {
      observer.disconnect()
      canvas.removeEventListener('webglcontextlost', lost)
      cancelAnimationFrame(frame.current); frame.current = 0
      scene.current?.dispose(); scene.current = null
      canvas.remove()
    }
  }, [points])

  // The one movement: from the map to the side view, and back when the reader returns to the map.
  useEffect(() => {
    const from = { ...pose.current }, to = leaving ? START : { ...side.current, turn: 1 }
    const at = (t: number) => { pose.current = { yaw: from.yaw + (to.yaw - from.yaw) * t, pitch: from.pitch + (to.pitch - from.pitch) * t, turn: from.turn + (to.turn - from.turn) * t } }
    const done = () => { if (leaving) latest.current.onLeft() }
    if (reduced) { at(1); actions.current.request(); done(); return }
    let raf = 0
    const began = performance.now()
    const step = (time: number) => {
      const t = clamp((time - began) / TURN_MS, 0, 1)
      at(ease(t)); actions.current.draw()
      if (t < 1) raf = requestAnimationFrame(step); else done()
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [leaving, reduced, points])

  useEffect(() => {
    const until = series.findIndex((d) => d.date === progress)
    scene.current?.setDays(until < 0 ? series.length - 1 : until, points.find((p) => p?.date === day) ?? null)
    actions.current.request()
  }, [series, points, day, progress])

  // Drag turns the tunnel within limits; a click or tap picks the nearest day. Vertical swipes still scroll the page.
  const drag = useRef<{ x: number; y: number; yaw: number; pitch: number; moved: boolean } | null>(null)
  const dayAt = (event: React.PointerEvent) => { const r = event.currentTarget.getBoundingClientRect(), i = scene.current?.nearest(event.clientX - r.left, event.clientY - r.top, REACH); return typeof i === 'number' ? series[i].date : null }
  const onPointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (event.buttons === 0) drag.current = null      // the button was released outside the plot
    const from = drag.current
    if (!from) { if (event.pointerType === 'mouse') onHover(dayAt(event)); return }
    const dx = event.clientX - from.x, dy = event.clientY - from.y
    if (!from.moved && Math.hypot(dx, dy) < 5) return
    if (!from.moved) { from.moved = true; onHover(null); event.currentTarget.setPointerCapture?.(event.pointerId) }
    if (leaving || pose.current.turn < 1) return
    side.current = { yaw: clamp(from.yaw - dx * 0.2, 60, 120), pitch: clamp(from.pitch + dy * 0.15, 0, 30) }
    pose.current = { ...side.current, turn: 1 }
    request()
  }
  const onPointerUp = (event: React.PointerEvent) => { const date = drag.current && !drag.current.moved ? dayAt(event) : null; drag.current = null; if (date) onPick(date) }

  return <>
    <div ref={box} className="tunnel-plot" role="img"
      aria-label={`Behaviour map through time, from ${fmtDate(series[0]?.date)} to ${fmtDate(series[series.length - 1]?.date)}. The tube is the normal region; the path is the asset, one position per day. ${fmtDate(day)} is marked.`}
      onPointerDown={(e) => { if (e.button === 0) drag.current = { x: e.clientX, y: e.clientY, ...side.current, moved: false } }} onPointerMove={onPointerMove} onPointerUp={onPointerUp}
      onPointerCancel={() => { drag.current = null }} onPointerLeave={() => onHover(null)}>
      <span ref={oldest} className="tunnel-end">{fmtDate(series[0]?.date)}</span><span ref={newest} className="tunnel-end">{fmtDate(series[series.length - 1]?.date)}</span>
    </div>
    <p className="tunnel-axes"><span>Left to right: time</span><span>Up: {axes[1]}</span><span>Towards you: {axes[0]}</span></p>
    <ul className="chart-legend" aria-label="Legend"><li><i className="key key-region" aria-hidden="true" />Normal region</li><li><i className="key key-trail" aria-hidden="true" />Day inside</li><li><i className="key key-path-outside" aria-hidden="true" />Day outside</li><li><i className="key key-signal" aria-hidden="true" />Day that raised a signal</li><li><i className="key key-now" aria-hidden="true" />Selected day</li></ul>
    <p className="note">{signalText(signals)} Drag to turn the view.</p>
  </>
}
