import type { ReactNode } from 'react'
import type { TodayRow } from '../../types/api'
import { ASSET_CLASS_LABEL, EXCHANGE_LABEL, fmtDate, fmtScore } from '../../utils/format'
import { cryptoListing } from '../../utils/listing'
import { ScoreBar } from '../adaptive/ScoreBar'
import { Badge } from '../common/Badge'
import { driverText, missedText, signalText } from './words'

/** One asset. The link covers the whole row; `action` (the star) stays separately clickable. */
export function TodayRowItem({ row, action }: { row: TodayRow; action?: ReactNode }) {
  const venue = cryptoListing(row.instrument_id)?.venue ?? (row.exchange && row.asset_class !== 'forex' ? EXCHANGE_LABEL[row.exchange] : undefined)
  const older = row.freshness.status !== 'current'
  return <li className={`today-row${row.unusual ? ' is-unusual' : ''}${older ? ' is-older' : ''}${action ? ' has-action' : ''}`}>
    {action}
    <div className="today-asset">
      <h3><a href={`/intelligence?id=${encodeURIComponent(row.instrument_id)}`}>{row.asset_class === 'crypto' || row.asset_class === 'forex' ? row.short_name : row.name}</a></h3>
      <p>{ASSET_CLASS_LABEL[row.asset_class] ?? row.asset_class}{venue && ` · ${venue}`}{row.asset_class === 'crypto' && ` · ${row.symbol}`}</p>
    </div>
    {row.ratio !== null && row.score !== null && row.adaptive_limit !== null
      ? <><p className="today-ratio"><b>{fmtScore(row.ratio < 1 ? Math.min(row.ratio, 0.99) : row.ratio)}×</b><small>its limit</small></p>
        <div className="today-score"><ScoreBar score={row.score} limits={[{ kind: 'fixed', value: row.fixed_limit }, { kind: 'adaptive', value: row.adaptive_limit }]} compact />
          <p aria-hidden="true">score <b>{fmtScore(row.score)}</b> · own {fmtScore(row.adaptive_limit)} · fixed {fmtScore(row.fixed_limit)}</p></div></>
      : <p className="today-reason">{row.no_limit_reason}{row.score !== null && ` Score ${fmtScore(row.score)}, fixed limit ${fmtScore(row.fixed_limit)}.`}</p>}
    <div className="today-why"><p>{driverText(row)}</p><p>{row.triggers.length ? `Signals: ${signalText(row.triggers)}` : 'No signal'}</p></div>
    <div className="today-date"><time dateTime={row.date ?? undefined}>{fmtDate(row.date)}</time>{older ? <Badge tone="warning">older · {missedText(row)}</Badge> : <small>{row.in_progress ? 'day not finished' : 'up to date'}</small>}</div>
  </li>
}
