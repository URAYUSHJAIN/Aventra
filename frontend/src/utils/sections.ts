import type { Assessment, Intelligence, MarketAlert } from '../types/api'
import { fmtDate, fmtRiskScore, fmtScore } from './format'

// The one-line summaries of the folded sections. Every number comes from the result; a missing part is named as missing.

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
const list = (items: string[]) => (items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`)
const lowerFirst = (text: string) => text.charAt(0).toLowerCase() + text.slice(1)

export const alertLine = (alert: MarketAlert) => `Raised by ${plural(alert.triggers.length, 'signal')}: ${alert.triggers.map((t) => lowerFirst(t.label)).join('; ')}. Risk ${fmtRiskScore(alert.risk.score)} out of 100.`

export function behaviourLine({ fingerprint }: Intelligence) {
  if (fingerprint.status === 'insufficient_history') return 'Not enough history to say what is normal for this asset.'
  const measured = fingerprint.dimensions.filter((d) => d.robust_z !== null)
  const far = measured.filter((d) => Math.abs(d.robust_z!) >= 2)
  return far.length === 0 ? `Latest day: all ${plural(measured.length, 'signal')} close to usual.` : `Latest day: ${far.length} of ${plural(measured.length, 'signal')} outside their usual range (${list(far.map((d) => lowerFirst(d.label)))}).`
}

export function anomalyLine(data: Intelligence, focus: Assessment | null) {
  const { flagged_count: flagged, window, threshold } = data.anomaly
  const history = `${flagged === 0 ? 'No day' : plural(flagged, 'day')} out of ${window.bars} reached the fixed limit of ${fmtScore(threshold)}.`
  if (!focus) return history
  return focus.anomaly.score_status === 'not_scored' ? `This day could not be scored. ${history}` : `Score ${fmtScore(focus.anomaly.anomaly_score)}, ${focus.anomaly.severity.toLowerCase()}. ${history}`
}

export function buildUpLine(data: Intelligence, focus: Assessment | null) {
  if (!data.escalation) return 'Not in this result: it was stored before this check existed.'
  if (data.escalation.status !== 'ok') return 'Not available: not enough history.'
  const view = focus?.escalation
  if (!view) return focus ? 'Not enough history to judge this day.' : `${plural(data.escalation.alerts.length, 'alert period')} in this window.`
  const driver = view.driver_label ? ` of ${view.driver_label}${view.started ? ` since ${fmtDate(view.started)}` : ''}` : ''
  if (view.stage === 'alert') return `A build-up${driver} reached its alert limit.`
  if (view.stage === 'building') return `A build-up${driver}. It has not reached its alert limit.`
  return view.stage === 'quiet' ? 'No build-up of smaller unusual moves.' : 'Not enough history to judge this day.'
}

export function newsLine(data: Intelligence) {
  const { news } = data, tone = data.adaptive?.status === 'ok' ? data.adaptive.sentiment : undefined, seen = tone?.articles?.length ?? 0
  const own = news.status === 'unavailable' ? '' : news.items.length ? `${plural(news.items.length, 'linked headline')}, ${plural(news.sentiment_summary.scored, 'tone')} measured.` : 'No linked headlines found.'
  const gdelt = seen ? `${plural(seen, 'headline')} seen by GDELT.` : ''
  if (own || gdelt) return [own, gdelt].filter(Boolean).join(' ')
  return tone?.status === 'no_relevant_news' ? 'No headlines about this asset were found.' : 'No news source is available for this asset on this server.'
}

export function correlationLine({ correlation }: Assessment) {
  if (correlation.status === 'news_unavailable') return 'Not assessed, because no news was available.'
  if (correlation.status === 'no_aligned_news') return 'No linked headline was published around this day.'
  return `${plural(correlation.matches.length, 'headline')} published around this day. This does not show a cause.`
}

export function riskLine({ risk, anomaly }: Assessment) {
  if (anomaly.score_status === 'not_scored') return 'No risk score: this day could not be scored.'
  return `${fmtRiskScore(risk.score)} out of 100, ${risk.level.toLowerCase()}. ${risk.basis === 'market_and_news' ? 'Based on market behaviour and news.' : 'Based on market behaviour only, without news.'}`
}

export const evidenceLine = ({ evidence }: Assessment) => `${plural(evidence.length, 'dated fact')} behind this result, each with its source.`
