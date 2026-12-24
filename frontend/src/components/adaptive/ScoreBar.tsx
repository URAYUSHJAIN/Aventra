import { fmtScore } from '../../utils/format'

export interface ScoreLimit { kind: 'fixed' | 'adaptive'; value: number }
const percent = (v: number) => `${Math.min(100, Math.max(0, v * 100))}%`

/** A score from 0 to 1 with a tick for each limit it was compared with. `compact` leaves out the caption (the numbers stay in the text alternative). */
export function ScoreBar({ score, limits, compact = false }: { score: number; limits: ScoreLimit[]; compact?: boolean }) {
  return <div className={`score-track${compact ? ' is-compact' : ''}`} role="img" aria-label={`Score ${fmtScore(score)}${limits.map((l) => `; ${l.kind} limit ${fmtScore(l.value)}`).join('')}`}>
    <i><b style={{ width: percent(score) }} />{limits.map((l) => <span key={l.kind} className={l.kind === 'adaptive' ? 'tick-adaptive_limit' : 'tick-fixed_threshold'} style={{ left: percent(l.value) }} />)}</i>
    {!compact && <p><b>{fmtScore(score)}</b> score{limits.map((l) => <span key={l.kind}> · {l.kind} limit {fmtScore(l.value)}</span>)}</p>}
  </div>
}
