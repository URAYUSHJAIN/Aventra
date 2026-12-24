import { useRef, useState } from 'react'
import type { Claim, ClaimStatus } from '../../data/patentClaims'

export const elementId = (claim: number, element: number) => `claim-${claim + 1}-${element + 1}`

/** Every claimed element as one segment, in claim order. One tab stop: arrow keys move along the bar, Enter goes to the element in the list. */
export function CoverageBar({ claims, statusText, onChoose }: { claims: Claim[]; statusText: Record<ClaimStatus, string>; onChoose: (id: string) => void }) {
  const segments = claims.flatMap((claim, c) => claim.elements.map((e, i) => ({ id: elementId(c, i), claim: claim.id, starts: i === 0 && c > 0, ...e })))
  const [current, setCurrent] = useState(0)
  const [named, setNamed] = useState<number | null>(null)
  const bar = useRef<HTMLDivElement>(null)
  const onKeyDown = (event: React.KeyboardEvent) => {
    const last = segments.length - 1
    const next = { ArrowRight: Math.min(last, current + 1), ArrowLeft: Math.max(0, current - 1), Home: 0, End: last }[event.key]
    if (next === undefined) return
    event.preventDefault()
    setCurrent(next)
    bar.current?.querySelectorAll('button')[next]?.focus()
  }
  const shown = named === null ? null : segments[named]
  return <div className="coverage">
    <div ref={bar} className="coverage-bar" role="toolbar" aria-label="All claimed elements in claim order" onKeyDown={onKeyDown} onPointerLeave={() => setNamed(null)}>
      {segments.map((s, i) => <button type="button" key={s.id} className={`is-${s.status}${s.starts ? ' starts-claim' : ''}`} tabIndex={i === current ? 0 : -1} aria-label={`${s.claim}: ${s.element}. ${statusText[s.status]}`}
        onPointerEnter={() => setNamed(i)} onFocus={() => { setCurrent(i); setNamed(i) }} onBlur={() => setNamed(null)} onClick={() => onChoose(s.id)}><i /></button>)}
    </div>
    <p className="coverage-name" aria-hidden="true">{shown ? <><b>{shown.claim}</b> {shown.element} · {statusText[shown.status]}</> : 'Every claimed element, in claim order. Choose a segment to go to it.'}</p>
  </div>
}
