import { useLayoutEffect, useRef, useState } from 'react'
import type { Intelligence, TriggerName } from '../../types/api'
import { fmtDate, fmtScore } from '../../utils/format'

export interface DayOption { date: string; label?: string; hint?: string }

const RECENT = 3

/** What raised a day, by the strongest reason: the fixed limit, the asset's own limit, the deviation metrics, then a build-up. */
export function triggerLabel(triggers: readonly TriggerName[], threshold: number) {
  return triggers.includes('fixed_threshold') ? `${fmtScore(threshold)} limit` : triggers.includes('adaptive_limit') ? 'over its own limit' : triggers.includes('deviation_consensus') ? 'unusual mix' : triggers.includes('escalation') ? 'build-up' : 'alert'
}

/** Days that raised an alert (fixed limit, own limit, deviation metrics or build-up), newest first, without the latest day. */
export function alertDays(data: Intelligence): DayOption[] {
  const threshold = data.anomaly.threshold, days = new Map<string, DayOption>()
  data.events.forEach((e) => days.set(e.trading_date, { date: e.trading_date, label: triggerLabel(['fixed_threshold'], threshold), hint: `Score at or above the fixed limit of ${fmtScore(threshold)} (${e.anomaly.severity.toLowerCase()})` }))
  if (data.adaptive?.status === 'ok') data.adaptive.alerts.forEach((a) => days.set(a.trading_date, { date: a.trading_date, label: triggerLabel(a.triggers.map((t) => t.name), threshold), hint: a.triggers.map((t) => t.label).join(', ') }))
  days.delete(data.current_assessment.trading_date)
  return [...days.values()].sort((a, b) => b.date.localeCompare(a.date))
}

// Which day the page is about. "Latest" comes first and is the default; the other days are the ones that raised an alert.
export function DayPicker({ latest, inProgress, days, selected, onSelect }: { latest: string; inProgress: boolean; days: DayOption[]; selected: string; onSelect: (date: string | null) => void }) {
  const track = useRef<HTMLDivElement>(null)
  const [all, setAll] = useState(false)
  const [thumb, setThumb] = useState<{ left: number; width: number } | null>(null)
  // An older chosen day takes the place of the last recent one, so the row keeps its width and nothing is cut off.
  const recent = days.findIndex((d) => d.date === selected) >= RECENT ? RECENT - 1 : RECENT
  const shown = all || days.length <= RECENT + 1 ? days : days.filter((d, i) => i < recent || d.date === selected)
  const hidden = days.length - shown.length
  useLayoutEffect(() => {
    const place = () => {
      const active = track.current?.querySelector<HTMLElement>('[aria-pressed="true"]')
      setThumb(active ? { left: active.offsetLeft, width: active.offsetWidth } : null)
      return active
    }
    const active = place(), box = track.current
    if (active && box && (active.offsetLeft < box.scrollLeft || active.offsetLeft + active.offsetWidth > box.scrollLeft + box.clientWidth)) box.scrollLeft = Math.max(0, active.offsetLeft - 24)
    window.addEventListener('resize', place)
    // Web fonts change the width of the buttons when they arrive.
    let live = true
    void document.fonts?.ready.then(() => { if (live) place() })
    return () => { live = false; window.removeEventListener('resize', place) }
  }, [selected, shown.length, inProgress])
  // The button disappears when it is used, so the focus moves to the first day it revealed.
  const reveal = () => { setAll(true); setTimeout(() => track.current?.querySelectorAll<HTMLElement>('button')[recent + 1]?.focus()) }
  return <div className="day-picker" role="group" aria-label="Day shown in the panels">
    <span className="day-picker-label" aria-hidden="true">Day</span>
    <div className="day-picker-track" ref={track}>
      {thumb && <i className="day-thumb" aria-hidden="true" style={{ width: thumb.width, transform: `translateX(${thumb.left}px)` }} />}
      <button type="button" aria-pressed={selected === latest} onClick={() => onSelect(null)}><b>Latest</b> · {fmtDate(latest)}{inProgress && <em>in progress</em>}</button>
      {shown.map((d) => <button type="button" key={d.date} aria-pressed={selected === d.date} onClick={() => onSelect(d.date)} title={d.hint}>{fmtDate(d.date)}{' '}{d.label && <small>{d.label}</small>}</button>)}
      {hidden > 0 && <button type="button" className="day-more" onClick={reveal}>{hidden} more alert day{hidden === 1 ? '' : 's'}</button>}
    </div>
    {days.length === 0 && <span className="day-picker-none">No alert days in this window</span>}
  </div>
}
