import type { AdaptiveReady, Assessment, ContributingFeature, EscalationView, Intelligence, IntelligenceAsset, MarketAlert, ValueKind, VerdictState, VerdictTone } from '../types/api'
import { fmtDate, fmtDateTime, fmtScore } from './format'
import { outsideRun, outsideRunText } from './trajectory'

// Plain sentences about one day, built only from values the API sent. Nothing here says why the market moved.

export type DayState = VerdictState | 'below_fixed_only'      // below_fixed_only: no alert, and the asset's own limit is unknown
export interface VerdictWords { state: DayState; tone: VerdictTone; headline: string; reason: string; outside: string | null }

const TONES: Record<DayState, VerdictTone> = { calm_usual: 'positive', calm_unusual: 'elevated', turbulent_usual: 'warning', turbulent_unusual: 'negative', flagged_fixed_only: 'elevated', escalation_alert: 'elevated', not_scored: 'neutral', below_fixed_only: 'neutral' }
const SUBJECT: Record<ValueKind, string> = { price: 'Price', nav: 'The fund’s value', reference_rate: 'The rate', yield: 'The yield', index_level: 'The index' }
/** From this many robust standard deviations a value is "far" from usual. Listed values start at 2 (ml/anomaly/explain.py). */
const FAR = 4

/** API sentences contain ISO dates and UTC timestamps; readers get the same format as everywhere else on the page. */
export const readable = (text: string) => text
  .replace(/\b\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|\+00:00)(?=(?: UTC)?)( UTC)?/g, (iso) => fmtDateTime(iso.replace(/ UTC$/, '')))
  .replace(/\b\d{4}-\d\d-\d\d\b/g, (iso) => fmtDate(iso))

/** Short name for sentences, as in ml/adaptive/alerts.py. */
export function shortName({ name, symbol, asset_class }: Pick<IntelligenceAsset, 'name' | 'symbol' | 'asset_class'>) {
  if (asset_class === 'crypto') return name.split(' / ')[0]
  return asset_class === 'forex' && symbol.length === 6 ? `${symbol.slice(0, 3)}/${symbol.slice(3)}` : name
}

const digits = (percent: number) => (Math.abs(percent) >= 10 ? 0 : Math.abs(percent) >= 1 ? 1 : 2)
const pct = (fraction: number) => `${Math.abs(fraction * 100).toFixed(digits(fraction * 100))}%`
const signedPct = (fraction: number) => `${fraction < 0 ? '-' : '+'}${pct(fraction)}`
const bp = (value: number) => `${value < 0 ? '-' : '+'}${Math.abs(value).toFixed(1)} bp`
const side = (value: number) => (value >= 0 ? 'above' : 'below')
const lower = (text: string) => text.charAt(0).toLowerCase() + text.slice(1)

/** What the price did, per signal. Moves of the day come first, slower signals after them. Trading volume has its own sentence. */
const CLAUSES: Record<string, (value: number) => string> = {
  return_1: (v) => `moved ${signedPct(v)}`, change_bp: (v) => `moved ${bp(v)}`, range_pct: (v) => `swung ${pct(v)} in the day`, gap_pct: (v) => `opened ${signedPct(v)} from the previous close`,
  relative_return: (v) => `moved ${signedPct(v)} against its benchmark`,
  ma20_distance: (v) => `was ${pct(v)} ${side(v)} its 20-day average`, level_distance_bp: (v) => `was ${Math.abs(v).toFixed(1)} bp ${side(v)} its 20-day average`, drawdown: (v) => `was ${pct(v)} below its peak`,
  volatility_20: (v) => `moved about ${pct(v)} a day over the last 20 days`, volatility_bp_20: (v) => `moved about ${Math.abs(v).toFixed(1)} bp a day over the last 20 days`,
}
const ORDER = Object.keys(CLAUSES)

function comparison({ value, baseline_median: usual, robust_z: z }: ContributingFeature) {
  return `${Math.abs(z) >= FAR ? 'far ' : ''}${Math.abs(value) >= Math.abs(usual) ? 'more' : 'less'} than usual`
}

/** "Price moved +6.6% and swung 11% in the day, both far more than usual." Null when no signal was far from usual. */
export function movesSentence(features: ContributingFeature[], kind: ValueKind): string | null {
  const parts = features.filter((f) => f.feature in CLAUSES).sort((a, b) => ORDER.indexOf(a.feature) - ORDER.indexOf(b.feature)).slice(0, 2).map((f) => ({ clause: CLAUSES[f.feature](f.value), tail: comparison(f) }))
  const volume = features.find((f) => f.feature === 'log_volume')
  const sentences: string[] = []
  if (parts.length === 1) sentences.push(`${SUBJECT[kind]} ${parts[0].clause}, ${parts[0].tail}.`)
  if (parts.length === 2) sentences.push(parts[0].tail === parts[1].tail ? `${SUBJECT[kind]} ${parts[0].clause} and ${parts[1].clause}, both ${parts[0].tail}.` : `${SUBJECT[kind]} ${parts[0].clause}, ${parts[0].tail}, and ${parts[1].clause}, ${parts[1].tail}.`)
  if (volume) {      // the signal is log(1 + volume)
    const usual = Math.expm1(volume.baseline_median)
    sentences.push(usual > 0 ? `Trading volume was ${(Math.expm1(volume.value) / usual).toFixed(1)}× its usual level.` : 'Trading volume was far from its usual level.')
  }
  return sentences.length ? sentences.join(' ') : null
}

/** For an alert day without a stored assessment: which signals weigh most in its score. */
function weightsSentence(alert: MarketAlert): string | null {
  const top = alert.attribution.status === 'ok' ? alert.attribution.contributions.filter((c) => c.effect === 'raises').sort((a, b) => b.percent - a.percent).slice(0, 2) : []
  if (top.length === 0) return null
  const what = alert.attribution.explains === 'ensemble_score' ? 'the day’s score' : 'the day’s distance from normal'
  const [first, second] = top
  if (!second || second.percent < 10) return `${first.label} (${first.percent.toFixed(0)}%) counts most in ${what}.`
  return `${first.label} (${first.percent.toFixed(0)}%) and ${lower(second.label)} (${second.percent.toFixed(0)}%) count most in ${what}.`
}

/** The build-up behind a day: the day's own view, or the alert period it belongs to. */
function buildUp(data: Intelligence, date: string, focus: Assessment | null): Pick<EscalationView, 'driver_label' | 'started' | 'observations'> | null {
  if (focus?.escalation?.stage === 'alert') return focus.escalation
  return data.escalation?.alerts?.find((a) => a.date <= date && date <= a.until) ?? null
}

interface Raised { adaptive: boolean; fixed: boolean; metrics: boolean; buildUp: boolean }

function decide(state: VerdictState | undefined, raised: Raised, turbulent: boolean, notScored: boolean, adaptive: boolean): DayState {
  if (notScored || state === 'not_scored') return 'not_scored'
  if (state === 'calm_unusual' || state === 'turbulent_unusual') return state
  if (raised.adaptive || raised.metrics) return turbulent ? 'turbulent_unusual' : 'calm_unusual'
  // Results stored before these two states existed called such a day "usual" although it raised an alert.
  if (raised.fixed) return 'flagged_fixed_only'
  if (raised.buildUp) return 'escalation_alert'
  return state ?? (adaptive ? (turbulent ? 'turbulent_usual' : 'calm_usual') : 'below_fixed_only')
}

function headlineFor(state: DayState, name: string, regime: string, since: string | null, adaptive: boolean) {
  const period = { calm: ', in an otherwise calm period', normal: ', in a normal period' }[regime] ?? ''
  return {
    calm_usual: `Nothing unusual: ${name} is behaving normally.`, turbulent_usual: `The market is turbulent, but ${name} is within its adjusted range.`,
    calm_unusual: `Unusual for ${name}${period}.`, turbulent_unusual: `Unusual for ${name}, even in a turbulent period.`,
    flagged_fixed_only: adaptive ? `Above the fixed limit, but within ${name}’s own adjusted range.` : `Unusual for ${name}: above the fixed limit.`,
    escalation_alert: `No single unusual day, but unusual behaviour has built up${since ? ` since ${fmtDate(since)}` : ''}.`,
    not_scored: 'This day could not be scored.', below_fixed_only: `No unusual score for ${name} on this day.`,
  }[state]
}

const WHY_NO_LIMIT = { insufficient_history: 'there are not enough earlier days', failed: 'the calculation failed', missing: 'this result was stored before it existed' }

/** The answer for one day. `focus` is its stored assessment, `alert` its alert; the latest day always has an assessment. */
export function verdictWords(data: Intelligence, date: string, focus: Assessment | null, alert: MarketAlert | null): VerdictWords {
  const ready: AdaptiveReady | null = data.adaptive?.status === 'ok' ? data.adaptive : null
  const latest = date === data.current_assessment.trading_date
  const day = ready?.series.find((d) => d.date === date)
  const fullName = shortName(data.asset), kind = data.capabilities.value_kind, threshold = fmtScore(data.anomaly.threshold)
  // The full name stands right above the verdict; a long fund or company name would fill the headline.
  const name = fullName.length <= 24 ? fullName : data.asset.asset_class === 'mutual_fund' ? 'this fund' : 'this asset'
  const triggers = new Set([...(latest ? ready?.current.triggers ?? [] : []), ...(day?.triggers ?? []), ...(alert?.triggers.map((t) => t.name) ?? [])])
  const score = focus?.anomaly.anomaly_score ?? alert?.score ?? day?.score ?? null
  const limit = (latest ? ready?.current.limit : null) ?? day?.limit ?? alert?.triggers.find((t) => t.name === 'adaptive_limit')?.limit ?? null
  const regime = (latest ? ready?.regime.label : null) ?? day?.regime ?? alert?.regime ?? 'unknown'
  const turbulent = regime === 'turbulent'
  const built = buildUp(data, date, focus)
  const raised: Raised = { adaptive: triggers.has('adaptive_limit'), fixed: triggers.has('fixed_threshold') || Boolean(focus?.anomaly.is_anomaly), metrics: triggers.has('deviation_consensus'), buildUp: triggers.has('escalation') || built !== null }
  const sent = latest ? ready?.verdict : undefined
  const state = decide(sent?.state ?? alert?.state, raised, turbulent, focus?.anomaly.score_status === 'not_scored', ready !== null)
  const own = `this asset’s own limit${limit === null ? '' : ` of ${fmtScore(limit)}`}`

  const moves = state === 'not_scored' ? null : focus ? movesSentence(focus.anomaly.contributing_features, kind) : alert ? weightsSentence(alert) : null
  const text: string[] = []
  if (moves) text.push(moves)
  else if (focus && state !== 'not_scored') {
    const { return_1: change, change_bp: changeBp } = data.market.latest
    const move = !latest ? null : kind === 'yield' ? (typeof changeBp === 'number' ? `moved ${bp(changeBp)}` : null) : typeof change === 'number' ? `moved ${signedPct(change)}` : null
    text.push(move ? `${SUBJECT[kind]} ${move}, and every measured signal stayed close to usual.` : 'Every measured signal stayed close to usual.')
  }

  const driver = built?.driver_label ? `a build-up of ${built.driver_label}` : 'a build-up of smaller unusual moves'
  const since = built?.started ? ` since ${fmtDate(built.started)}` : ''
  if (state === 'not_scored') text.push('A value needed for the score is missing, so this day has no verdict. That does not mean it was normal.')
  else if (state === 'calm_unusual' || state === 'turbulent_unusual') {
    if (raised.adaptive && raised.fixed) text.push(`The day’s score is above both ${own} and the fixed limit of ${threshold}.`)
    else if (raised.adaptive) text.push(`The day’s score is above ${own}. The fixed limit of ${threshold} would have missed it.`)
    else if (raised.metrics) text.push(`Its signals together are far from this asset’s normal${raised.fixed ? `, and the score is above the fixed limit of ${threshold}` : ', although the score itself stays below its limit'}.`)
    if (raised.buildUp) text.push(`In addition, ${driver}${since} reached its own limit.`)
  } else if (state === 'flagged_fixed_only') {
    text.push(ready ? `The day’s score is above the fixed limit of ${threshold}, but below ${own}, which follows the asset’s own past.` : `The day’s score is above the fixed limit of ${threshold}.`)
    if (raised.buildUp) text.push(`In addition, ${driver}${since} reached its own limit.`)
  } else if (state === 'escalation_alert') {
    text.push(`The day itself stays below its limit, but ${driver}${since} reached the limit for build-ups.`)
  } else if (state === 'below_fixed_only') text.push(`The day’s score stays below the fixed limit of ${threshold}.`)
  else {
    const base = latest && ready && ready.current.base_quantile !== null ? Math.max(ready.current.base_quantile, ready.limit_method.floor) : null
    // Checked against the limit formula (ml/adaptive/limits.py): at medium volatility the limit would be `base`.
    if (turbulent && base !== null && score !== null && limit !== null && score > base && score < limit) text.push('That would raise an alert in a normal period. The last 20 days were volatile, so this asset’s limit is higher now, and the day stays below it.')
    else if (moves) text.push(`That is not enough to raise an alert: ${turbulent ? 'the last 20 days have been volatile, and ' : ''}the day’s score stays below ${own}.`)
    else text.push(`The day’s score stays below ${own}, so there is no alert.`)
  }
  if (!ready && state !== 'not_scored') text.push(`This asset’s own limit is not available: ${WHY_NO_LIMIT[data.adaptive?.status === 'failed' || data.adaptive?.status === 'insufficient_history' ? data.adaptive.status : 'missing']}.`)
  if (latest && ready?.current.in_progress) text.push('The day is not finished, so this can still change.')

  const run = ready ? outsideRun(ready.series, date) : null
  return {
    state, headline: sent && sent.state === state ? readable(sent.headline).split(fullName).join(name) : headlineFor(state, name, regime, built?.started ?? null, ready !== null), reason: text.join(' '),
    tone: sent && sent.state === state ? sent.tone : TONES[state],
    outside: run && ready ? `On the behaviour map it ${run.days === 1 && !run.openStart ? 'is' : 'has been'} ${outsideRunText(ready.series, run)}. This alone is not an alert.` : null,
  }
}
