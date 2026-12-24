import { useEffect, useId, useRef, useState } from 'react'
import { Info, RefreshCw } from 'lucide-react'
import type { Adaptive, RegimeLabel, TriggerName, VerdictState } from '../../types/api'
import { fmtDate } from '../../utils/format'
import { Badge } from '../common/Badge'
import { useInsidePanel } from '../common/Panel'

export const REGIME_TEXT: Record<RegimeLabel, string> = { calm: 'Calm', normal: 'Normal', turbulent: 'Turbulent', unknown: 'Unknown' }
export const TRIGGER_TEXT: Record<TriggerName, string> = { fixed_threshold: 'above the fixed limit', adaptive_limit: 'above the adaptive limit', deviation_consensus: 'at least two deviation metrics beyond their limits', escalation: 'build-up alert' }
/** "calm" in a state name means "not turbulent" (it also covers a normal period). */
export const STATE_TEXT: Record<VerdictState, string> = {
  calm_usual: 'Not turbulent, asset as usual', calm_unusual: 'Not turbulent, asset unusual', turbulent_usual: 'Turbulent, asset within its range', turbulent_unusual: 'Turbulent, asset unusual even so',
  flagged_fixed_only: 'Above the fixed limit only', escalation_alert: 'Unusual behaviour built up over several days', not_scored: 'Not scored',
}

const NOT_VALIDATED = 'Additional signal · not validated'
const NOT_VALIDATED_MORE = 'It does not change the anomaly score, the 0.65 threshold or the risk score.'

/** The full notice in the verdict and on alert cards. Inside a Panel the same words sit behind a small info mark. */
export function NotValidatedBadge() {
  return useInsidePanel() ? <InfoMark label={NOT_VALIDATED} text={NOT_VALIDATED_MORE} />
    : <span className="not-validated"><Badge tone="info" className="badge-additional">{NOT_VALIDATED}</Badge><small>{NOT_VALIDATED_MORE}</small></span>
}

/** Opens on hover, focus and tap; Escape or leaving it closes it. The text is always there for screen readers. */
export function InfoMark({ label, text }: { label: string; text: string }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const root = useRef<HTMLSpanElement>(null)
  useEffect(() => {      // Safari on touch screens does not focus a tapped button, so it sends no blur
    if (!open) return
    const close = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false) }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])
  return <span ref={root} className={`info-mark${open ? ' is-open' : ''}`} onPointerEnter={(e) => { if (e.pointerType !== 'touch') setOpen(true) }} onPointerLeave={(e) => { if (e.pointerType !== 'touch') setOpen(false) }}>
    <button type="button" aria-label={label} aria-describedby={id} onClick={() => setOpen(true)} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false) }}><Info size={16} aria-hidden="true" /></button>
    <span role="tooltip" id={id} className="info-text"><b>{label}.</b> {text}</span>
  </span>
}

/** A date inside a panel title. Choosing another day tints it once, which shows the panels that follow the day. */
export function DayLabel({ date }: { date: string }) {
  const [shown, setShown] = useState({ date, changed: false })
  if (shown.date !== date) setShown({ date, changed: true })
  return <time key={date} dateTime={date} className={`day-label${shown.changed ? ' is-changed' : ''}`}>{fmtDate(date)}</time>
}

export function RerunButton({ onRerun }: { onRerun?: () => void }) {
  return onRerun ? <button type="button" className="chip-button" onClick={onRerun}><RefreshCw size={13} aria-hidden="true" /> Re-run analysis</button> : null
}

/** Shown when a stored result has no field for this feature. */
export function StoredBefore({ what, onRerun }: { what: string; onRerun?: () => void }) {
  return <div className="adaptive-missing"><p>{what} is not in this result: it was stored before this feature existed. Re-run the analysis to add it.</p><RerunButton onRerun={onRerun} /></div>
}

/** Why the adaptive layer has nothing to show; null when it is ready. */
export function AdaptiveUnavailable({ adaptive, what, onRerun }: { adaptive: Adaptive | undefined; what: string; onRerun?: () => void }) {
  if (!adaptive) return <StoredBefore what={what} onRerun={onRerun} />
  if (adaptive.status === 'ok') return null
  const why = adaptive.status === 'insufficient_history' ? 'not enough earlier days to compare with' : 'the calculation failed'
  return <div className="adaptive-missing" role="status"><p>{what} is unavailable: {why}{adaptive.reason && !/^[a-z_]+$/.test(adaptive.reason) ? ` (${adaptive.reason})` : ''}. The fixed-limit result below is not affected.</p>{adaptive.status === 'failed' && <RerunButton onRerun={onRerun} />}</div>
}
