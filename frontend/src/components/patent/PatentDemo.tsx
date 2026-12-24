import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, X } from 'lucide-react'
import { useApiResource } from '../../hooks/useApiResource'
import { getIntelligence } from '../../services/intelligenceApi'
import type { AdaptiveReady, FingerprintDimension, Intelligence, MarketAlert } from '../../types/api'
import { fmtDate, fmtDateTime, fmtDimension, fmtRiskScore, fmtScore } from '../../utils/format'
import { AttributionDetail } from '../adaptive/AttributionPanel'
import { ScoreBar, type ScoreLimit } from '../adaptive/ScoreBar'
import { ErrorState, LoadingState } from '../intelligence/StateViews'
import { adaptiveOnlyDay, asOfNow, DEMO, demoHref, demoInstruments, fixedLimitDay, getDemoAlerts, limitOf } from './demoDays'

interface Step { short: string; title: string; body: ReactNode; link: { href: string; text: string } }
interface Facts { data: Intelligence; adaptive: AdaptiveReady; own: MarketAlert; big: MarketAlert | null }

/** The usual range of one behaviour (5th to 95th percentile of earlier days) and the latest value. */
function UsualRange({ dimension: d }: { dimension: FingerprintDimension }) {
  if (d.value === null || d.p05 === null || d.p95 === null) return <li><strong>{d.label}</strong><p>not available for this day</p></li>
  const low = Math.min(d.p05, d.value), high = Math.max(d.p95, d.value), span = high - low || 1
  const at = (v: number) => 4 + ((v - low) / span) * 92
  const outside = d.value < d.p05 || d.value > d.p95
  return <li><strong>{d.label}</strong>
    <i aria-hidden="true"><b style={{ left: `${at(d.p05)}%`, width: `${at(d.p95) - at(d.p05)}%` }} /><u className={outside ? 'is-outside' : undefined} style={{ left: `${at(d.value)}%` }} /></i>
    <p>usually {fmtDimension(d.p05, d.unit)} to {fmtDimension(d.p95, d.unit)}, now <b>{fmtDimension(d.value, d.unit)}</b>{outside ? ' (outside)' : ''}</p></li>
}

const pair = (fixed: number, adaptive: number | null): ScoreLimit[] => [{ kind: 'fixed', value: fixed }, ...(adaptive === null ? [] : [{ kind: 'adaptive' as const, value: adaptive }])]

/** Why the latest limit is where it is, in the words that are true for these values. */
function limitReason({ current, regime, limit_method: method }: AdaptiveReady) {
  if (current.limit === null) return 'There is no adaptive limit for the latest day.'
  if (current.limit <= method.floor) return `It is at its fixed minimum of ${fmtScore(method.floor)}.`
  if (current.limit >= method.cap) return `It is at its fixed maximum of ${fmtScore(method.cap)}.`
  const base = current.base_quantile === null ? 'It follows the asset’s own recent scores' : `The asset’s own recent scores put it at ${fmtScore(current.base_quantile)}`
  if (method.regime_gain <= 0 || regime.limit_factor === 1) return `${base}.`
  return `${base}, and the ${regime.label} market ${regime.limit_factor > 1 ? 'raises' : 'lowers'} it (× ${regime.limit_factor.toFixed(2)}).`
}

/** What EXP-08 found, in the words that are true for this asset class. The numbers are in the experiment report. */
function tested(assetClass: string) {
  const crypto = 'On crypto as a whole the fixed limit did better in our test (EXP-08): it found more of the anomalies that we inserted, at about the same false-alarm rate.'
  const kind = { forex: 'forex', mutual_fund: 'mutual funds' }[assetClass]
  return kind ? `On ${kind} the adaptive limit found more of the anomalies that we inserted in our test (EXP-08), with more false alarms. On crypto as a whole the fixed limit did better.` : crypto
}

function buildSteps({ data, adaptive, own, big }: Facts): Step[] {
  const { current, limit_method: method } = adaptive
  const { name } = data.asset, href = (section: string, on?: string) => demoHref(data.instrument_id, section, on)
  const fixed = current.fixed_limit, limit = limitOf(own, 'adaptive_limit'), day = fmtDate(own.trading_date)
  const drivers = own.attribution.status === 'ok' ? [...own.attribution.contributions].sort((a, b) => b.percent - a.percent).slice(0, 2) : []
  const flagged = current.triggers.includes('adaptive_limit') || current.triggers.includes('fixed_threshold')
  const spared = !flagged && current.limit !== null && limit !== null && current.score !== null && current.limit > limit && current.score >= limit
  const verdict = current.score === null ? 'The latest day could not be scored.' : `The latest score of ${fmtScore(current.score)} is ${flagged ? 'flagged' : 'not flagged'}.${spared ? ` The limit of ${day} would have flagged it.` : ''}`
  const both = big !== null && limitOf(big, 'adaptive_limit') !== null
  const stored = big !== null && data.events.some((e) => e.trading_date === big.trading_date)
  return [
    { short: 'Normal', title: 'Every asset has its own normal.', link: { href: `/behavioural-fingerprint?id=${data.instrument_id}`, text: 'Open the behavioural fingerprint' },
      body: <><p>Aventra learns what is usual for {name} from {name} itself. The bar is its usual range; the dot is {fmtDate(data.fingerprint.as_of)}.</p>
        <ul className="demo-ranges">{data.fingerprint.dimensions.map((d) => <UsualRange key={d.feature} dimension={d} />)}</ul></> },
    { short: 'Own limit', title: `A fixed limit of ${fmtScore(fixed)} misses this day. The adaptive limit of ${fmtScore(limit)} catches it.`, link: { href: href('limit', own.trading_date), text: `Open ${day}` },
      body: <><p>On {day} {name} scored {fmtScore(own.score)}. The adaptive limit is drawn from its own earlier scores.{limit !== null && limit <= method.floor ? ` On this day it was at its fixed minimum of ${fmtScore(method.floor)}.` : ''}</p>
        <ScoreBar score={own.score!} limits={pair(fixed, limit)} />
        <p className="demo-caveat">This is one day, and an extra flag is not proof that the flag is correct. {tested(data.asset.asset_class)}</p></> },
    { short: 'Reasons', title: drivers.length === 2 ? `Why: ${drivers.map((d) => `${d.label.toLowerCase()} ${d.percent.toFixed(0)}%`).join(' and ')} of the ${own.attribution.explains === 'mahalanobis_sq' ? 'distance' : 'score'}.` : 'Why this day was flagged.', link: { href: href('drivers', own.trading_date), text: 'Open the drivers of this day' },
      body: <><p>Every alert says what drove it. The shares explain how the score was built, not why the market moved.</p><AttributionDetail attribution={own.attribution} /></> },
    { short: 'It moves', title: current.limit === null ? 'The limit moves with the market.' : `The limit moves with the market: on the latest day it is ${fmtScore(current.limit)}.`, link: { href: href('limit'), text: 'Open the limit chart' },
      body: <><p>{limitReason(adaptive)} {verdict}</p>
        <div className="demo-compare"><div><h4>{day}</h4><ScoreBar score={own.score!} limits={pair(fixed, limit)} /></div>
          <div><h4>{fmtDate(current.date)}, latest day{current.in_progress ? ' (in progress)' : ''}</h4>{current.score === null ? <p className="empty-note">Not scored.</p> : <ScoreBar score={current.score} limits={pair(fixed, current.limit)} />}</div></div></> },
    { short: 'Big day', title: !big ? 'No stored day is above the fixed limit.' : both ? 'A big day is caught by both.' : 'This day was caught by the fixed limit only.',
      link: big ? { href: href(stored ? 'risk' : 'limit', big.trading_date), text: stored ? 'Open its risk and evidence' : `Open ${fmtDate(big.trading_date)}` } : { href: href('limit'), text: 'Open the limit chart' },
      body: <>{big ? <><p>On {fmtDate(big.trading_date)} {name} scored {fmtScore(big.score)}. The risk score was {fmtRiskScore(big.risk.score)} of 100 ({big.risk.level.toLowerCase()}).</p><ScoreBar score={big.score!} limits={pair(fixed, limitOf(big, 'adaptive_limit'))} /></> : <p>The stored alerts of {name} hold no day above {fmtScore(fixed)}.</p>}
        <p className="demo-caveat">Daily data. {method.settings_source === 'provisional' ? 'Provisional limit settings, not validated.' : `Limit settings from ${method.settings_source}${adaptive.validated ? '' : ', not validated'}.`} The application is published, not granted.</p></> },
  ]
}

function Missing({ empty }: { empty: boolean }) {
  return <div className="demo-missing" role="status"><h3>{empty ? `Analyse ${DEMO.name} first` : 'No stored day fits this demo'}</h3>
    <p>{empty ? 'No alert is stored yet.' : 'No stored alert was raised by the adaptive limit alone.'} The steps use real results only.</p>
    {empty ? <a className="button button-primary button-md" href={`/intelligence?id=${DEMO.id}`}>Analyse {DEMO.name} <ArrowRight size={15} aria-hidden="true" /></a>
      : <a className="button button-primary button-md" href="/intelligence">Analyse another instrument <ArrowRight size={15} aria-hidden="true" /></a>}</div>
}

function Stepper({ facts, onClaims }: { facts: Facts; onClaims: () => void }) {
  const steps = buildSteps(facts)
  const [index, setIndex] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  const last = steps.length - 1
  useEffect(() => { heading.current?.focus({ preventScroll: true }) }, [index])
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const at = event.target instanceof Element ? event.target : null
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || at?.closest('input, select, textarea, [role="toolbar"], [role="slider"]')) return
      const by = { ArrowRight: 1, ArrowLeft: -1 }[event.key]
      if (!by) return
      event.preventDefault()
      setIndex((i) => Math.min(last, Math.max(0, i + by)))
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [last])
  const step = steps[index]
  return <>
    <ol className="demo-progress">{steps.map((s, i) => <li key={s.short}><button type="button" className={i <= index ? 'is-done' : undefined} aria-current={i === index ? 'step' : undefined} aria-label={`Step ${i + 1}: ${s.short}`} onClick={() => setIndex(i)}>{s.short}</button></li>)}</ol>
    <article className="demo-step" key={index}>
      <p className="eyebrow">Step {index + 1} of {steps.length}</p>
      <h3 ref={heading} tabIndex={-1}>{step.title}</h3>
      {step.body}
      <a className="text-link" href={step.link.href}>{step.link.text} <ArrowRight size={14} aria-hidden="true" /></a>
    </article>
    <div className="demo-controls">
      <button type="button" className="button button-secondary button-md" onClick={() => setIndex(index - 1)} disabled={index === 0}><ArrowLeft size={15} aria-hidden="true" /> Back</button>
      {index < last ? <button type="button" className="button button-primary button-md" onClick={() => setIndex(index + 1)}>Next <ArrowRight size={15} aria-hidden="true" /></button>
        : <button type="button" className="button button-primary button-md" onClick={onClaims}>See every claim <ArrowRight size={15} aria-hidden="true" /></button>}
    </div>
    <p className="note demo-source">Stored analysis of {facts.data.asset.name}, run {fmtDateTime(facts.data.generated_at)}. Arrow keys change the step, Escape closes.</p>
  </>
}

// The claimed idea in five steps, told with stored results. Nothing advances by itself.
export function PatentDemo({ onClose, onClaims }: { onClose: () => void; onClaims: () => void }) {
  const { state, reload } = useApiResource(async (signal): Promise<{ empty: boolean; facts: Facts | null }> => {
    const alerts = await getDemoAlerts(signal)
    // Only instruments with a fitting stored alert are asked for: another request could start an analysis.
    for (const id of demoInstruments(alerts).slice(0, 3)) {
      const data = await getIntelligence(id, { signal })
      if (data.adaptive?.status !== 'ok') continue
      const now = asOfNow(alerts.filter((a) => a.instrument_id === id), data.adaptive)      // so that the demo and the page it links to say the same
      const own = adaptiveOnlyDay(now)
      if (own) return { empty: false, facts: { data, adaptive: data.adaptive, own, big: fixedLimitDay(now) } }
    }
    return { empty: alerts.length === 0, facts: null }
  }, [])
  const close = useCallback((event: KeyboardEvent) => { if (event.key === 'Escape' && !event.defaultPrevented) onClose() }, [onClose])
  useEffect(() => { window.addEventListener('keydown', close); return () => window.removeEventListener('keydown', close) }, [close])
  const box = useRef<HTMLElement>(null)
  useEffect(() => { box.current?.focus({ preventScroll: true }); box.current?.scrollIntoView?.() }, [])

  let content: ReactNode
  if (state.data) content = state.data.facts ? <Stepper facts={state.data.facts} onClaims={onClaims} /> : <Missing empty={state.data.empty} />
  else if (state.status === 'error') content = <ErrorState message={state.error} onRetry={reload} />
  else content = <LoadingState message="Loading the stored results…" hint={null} />
  return <section ref={box} tabIndex={-1} className="patent-demo" aria-labelledby="demo-title">
    <header><h2 id="demo-title">The patent idea in 60 seconds</h2><button type="button" className="icon-button" onClick={onClose} aria-label="Close the demo"><X size={16} aria-hidden="true" /></button></header>
    {content}
  </section>
}
