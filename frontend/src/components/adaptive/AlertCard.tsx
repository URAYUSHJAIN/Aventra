import { useMemo, type ReactNode } from 'react'
import { ArrowRight } from 'lucide-react'
import type { MarketAlert } from '../../types/api'
import { fmtDate, fmtDateTime, fmtRiskScore, fmtScore } from '../../utils/format'
import { cryptoListing } from '../../utils/listing'
import { Badge, severityTone } from '../common/Badge'
import { AttributionDetail } from './AttributionPanel'
import { NotValidatedBadge, STATE_TEXT } from './common'
import { MapPlot } from './MapPlot'
import { ScoreBar, type ScoreLimit } from './ScoreBar'

const NO_DAYS: never[] = []

/** The limits this alert crossed; an alert stores no others. */
export const scoreLimits = (alert: MarketAlert): ScoreLimit[] => alert.triggers.flatMap((t) => (t.limit !== null && (t.name === 'fixed_threshold' || t.name === 'adaptive_limit') ? [{ kind: t.name === 'adaptive_limit' ? 'adaptive' as const : 'fixed' as const, value: t.limit }] : []))

export const alertDayHref = (alert: MarketAlert) => `/intelligence?id=${encodeURIComponent(alert.instrument_id)}&day=${alert.trading_date}`

// `linked` is false on the instrument's own page, where the link would lead back to it. `named` is false where the name already stands above the card.
// One alert with its reasons: what crossed which limit, what drove the score and where the day sits on the behaviour map.
export function AlertCard({ alert, fresh = false, linked = true, named = linked, actions, id, level = 2 }: { alert: MarketAlert; fresh?: boolean; linked?: boolean; named?: boolean; actions?: ReactNode; id?: string; level?: 2 | 3 }) {
  const Heading = level === 2 ? 'h2' : 'h3'
  // The alert day itself, never the day before it: a day with a missing input has no point.
  const marker = useMemo(() => alert.path.find((p) => p.date === alert.trading_date && p.x !== null && p.y !== null) ?? null, [alert.path, alert.trading_date])
  const headingId = `alert-${alert.alert_id}`
  const venue = cryptoListing(alert.instrument_id)?.venue
  return <article id={id} className={`alert-card${fresh ? ' is-fresh' : ''}${alert.withdrawn ? ' is-withdrawn' : ''}`} aria-labelledby={headingId}>
    <header className="alert-head">
      <div><p className="eyebrow">{alert.symbol}{venue && ` · ${venue}`} · {fmtDate(alert.trading_date)}{alert.is_current && ' · latest day'}</p><Heading id={headingId}>{named ? alert.name : 'Why this day raised an alert'}</Heading></div>
      <div className="alert-tags">{alert.withdrawn && <Badge>Withdrawn by a later analysis</Badge>}{fresh && !alert.withdrawn && <Badge tone="info">new</Badge>}<Badge tone={severityTone(alert.severity)}>{alert.severity}</Badge><span className="meta-tag">risk {fmtRiskScore(alert.risk.score)} / 100 · {alert.risk.level}</span></div>
    </header>
    <p className="alert-narrative">{alert.narrative}</p>
    <div className="alert-body">
      <div>
        <h3>Why it was raised</h3>
        <ul className="alert-triggers">{alert.triggers.map((t) => <li key={t.name}>{t.label}{t.value !== null && t.name !== 'deviation_consensus' && <small>{fmtScore(t.value)}{t.limit !== null && ` against ${fmtScore(t.limit)}`}</small>}</li>)}</ul>
        {alert.score !== null && <ScoreBar score={alert.score} limits={scoreLimits(alert)} />}
        <p className="note">State of the day: {STATE_TEXT[alert.state]}.</p>
      </div>
      <div><h3>What drove the score</h3><AttributionDetail attribution={alert.attribution} /></div>
      <div><h3>On the behaviour map</h3>
        {alert.region && marker ? <><MapPlot days={NO_DAYS} region={alert.region} path={alert.path} marker={marker} drawKey={alert.alert_id} label={`Path of the last ${alert.path.length} days. The alert day is ${marker.outside ? 'outside' : 'inside'} the normal region.`} />
          <p className="note">Last {alert.path.length} days; the alert day is {marker.outside ? 'outside' : 'inside'} the normal region.</p></> : <p className="empty-note">This day could not be placed on the map.</p>}</div>
    </div>
    <footer className="alert-foot"><NotValidatedBadge /><span className="meta-tag">first seen {fmtDateTime(alert.first_seen_at)}</span>{actions}
      {linked && <a className="text-link" href={alertDayHref(alert)}>Open this day <ArrowRight size={14} aria-hidden="true" /></a>}</footer>
  </article>
}
