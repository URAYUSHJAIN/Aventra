import { useLayoutEffect, useRef, useState } from 'react'
import type { Attribution, AttributionEffect } from '../../types/api'
import { useFirstVisible } from '../../hooks/useFirstVisible'
import { fmtScore, fmtSigned } from '../../utils/format'
import { MOTION_BASE_MS, MOTION_EASE, isMotionReduced } from '../../utils/motion'
import { Panel } from '../common/Panel'
import { DayLabel, NotValidatedBadge, StoredBefore } from './common'

interface Bar { key: string; label: string; value: number; percent: number; effect: AttributionEffect }

/** Horizontal bars in the order and with the percentages the API sent. They grow once, on the first view; later days move each bar from its old length. */
export function ContributionBars({ items, label, noun = 'score' }: { items: Bar[]; label: string; noun?: string }) {
  const [ref, seen] = useFirstVisible<HTMLUListElement>()
  const [grown, setGrown] = useState(false)      // moving a row in the list would start its growth again
  const lengths = useRef(new Map<string, number>())
  useLayoutEffect(() => {
    const before = lengths.current
    lengths.current = new Map(items.map((item) => [item.key, item.percent]))
    if (!grown || isMotionReduced()) return
    ref.current?.querySelectorAll<HTMLElement>('[data-bar]').forEach((bar) => {
      const from = before.get(bar.dataset.bar!) ?? 0, to = lengths.current.get(bar.dataset.bar!) ?? 0
      if (from !== to) bar.animate?.([{ width: `${from}%` }, { width: `${to}%` }], { duration: MOTION_BASE_MS, easing: MOTION_EASE })
    })
  }, [items, grown, ref])
  return <ul ref={ref} className={`contrib${seen ? ' is-seen' : ''}${grown ? ' is-grown' : ''}`} aria-label={label} onAnimationEnd={(e) => { if (e.currentTarget.lastElementChild?.contains(e.target as Node)) setGrown(true) }}>{items.map((item, i) => <li key={item.key} className={`contrib-row effect-${item.effect}`} style={{ '--i': i } as React.CSSProperties}>
    <span className="contrib-label">{item.label}</span>
    <strong>{item.percent.toFixed(1)}%</strong>
    <i aria-hidden="true"><b data-bar={item.key} style={{ width: `${item.percent}%` }} /></i>
    <small>{fmtSigned(item.value)} · {item.effect} the {noun}</small>
  </li>)}</ul>
}

const EMPTY: Record<string, string> = {
  nothing_to_attribute: 'The score is at its base value, so there is nothing to explain for this day.',
  not_scored: 'This day could not be scored, so there is nothing to explain.',
  failed: 'The contributions could not be computed for this day.',
}

export function AttributionDetail({ attribution }: { attribution: Attribution }) {
  if (attribution.status !== 'ok' || attribution.contributions.length === 0) return <p className="empty-note" role="status">{attribution.reason && !/^[a-z_]+$/.test(attribution.reason) ? attribution.reason : EMPTY[attribution.status] ?? EMPTY.failed}</p>
  const squared = attribution.explains === 'mahalanobis_sq'
  const top = attribution.contributions.reduce((a, b) => (b.percent > a.percent ? b : a))
  const sum = attribution.sum_of_contributions
  return <>
    <p className="adaptive-lead">{top.label} had the largest effect: <b>{top.percent.toFixed(1)}%</b> of all contributions.</p>
    <ContributionBars label="Contribution of each behaviour" items={attribution.contributions.map((c) => ({ ...c, key: c.group }))} noun={squared ? 'distance' : 'score'} />
    <p className="contrib-sum"><b>{fmtScore(attribution.score)}</b> = {fmtScore(attribution.base)} base {sum !== null && sum < 0 ? '−' : '+'} {fmtScore(sum === null ? null : Math.abs(sum))} contributions</p>
    {squared && <p className="note">These percentages explain the squared Mahalanobis distance, not the anomaly score: this day was flagged by the deviation metrics only.</p>}
  </>
}

// Exact Shapley values of the deployed score, computed by the pipeline. This panel only draws them.
export function AttributionPanel({ attribution, date, id, onRerun }: { attribution: Attribution | null | undefined; date: string; id?: string; onRerun?: () => void }) {
  return <Panel id={id} className="panel-attribution" eyebrow="EXPLANATION" titleId="attribution-title" title={<>What drove the score · <DayLabel date={date} /></>} aside={<NotValidatedBadge />}>
    {!attribution ? <StoredBefore what="The explanation of the score" onRerun={onRerun} /> : <>
      <AttributionDetail attribution={attribution} />
      <p className="note">Percentages compare the size of each effect and total 100. They explain how the score was built, not why the market moved.{attribution.method ? ` Method: ${attribution.method}.` : ''}</p>
    </>}
  </Panel>
}
