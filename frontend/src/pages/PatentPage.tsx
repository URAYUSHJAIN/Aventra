import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowRight, Check, CircleDashed, ExternalLink, Minus, Play } from 'lucide-react'
import record from '../assets/publications/patent-application-status.png'
import { Badge, type Tone } from '../components/common/Badge'
import { CopyButton } from '../components/common/CopyButton'
import { CoverageBar, elementId } from '../components/patent/CoverageBar'
import { adaptiveOnlyDay, demoHref, demoInstruments, getDemoAlerts } from '../components/patent/demoDays'
import { PatentDemo } from '../components/patent/PatentDemo'
import { CLAIMS, PATENT, type ClaimStatus } from '../data/patentClaims'

const STATUS: Record<ClaimStatus, { text: string; tone: Tone; icon: typeof Check }> = {
  implemented: { text: 'Implemented', tone: 'positive', icon: Check }, partial: { text: 'Partial', tone: 'warning', icon: CircleDashed }, not_implemented: { text: 'Not implemented', tone: 'neutral', icon: Minus },
}
const ORDER: ClaimStatus[] = ['implemented', 'partial', 'not_implemented']
const FACTS = [['Application number', PATENT.number], ['Type', PATENT.type], ['Applicant', PATENT.applicant], ['Filed', PATENT.filed], ['Published', PATENT.published], ['Status at the patent office', PATENT.office]]
const STATUS_TEXT: Record<ClaimStatus, string> = { implemented: STATUS.implemented.text, partial: STATUS.partial.text, not_implemented: STATUS.not_implemented.text }
const DEMO_HREF = '/patent?demo=1'
const demoInUrl = () => new URLSearchParams(window.location.search).get('demo') === '1'
const all = CLAIMS.flatMap((c) => c.elements)
const count = (status: ClaimStatus) => all.filter((e) => e.status === status).length

export function PatentPage() {
  const [filter, setFilter] = useState<ClaimStatus | null>(null)
  const [demo, setDemo] = useState(demoInUrl)
  const [adaptiveHref, setAdaptiveHref] = useState<string | null>(null)
  const [target, setTarget] = useState<string | null>(null)
  const starter = useRef<HTMLAnchorElement>(null)
  const shown = CLAIMS.map((claim, c) => ({ ...claim, elements: claim.elements.map((e, i) => ({ ...e, id: elementId(c, i) })).filter((e) => !filter || e.status === filter) })).filter((claim) => claim.elements.length > 0)

  useEffect(() => {      // links to the adaptive limit open a day that shows it at work; without one they open the latest day
    const controller = new AbortController()
    getDemoAlerts(controller.signal).then((alerts) => {
      const [id] = demoInstruments(alerts), day = adaptiveOnlyDay(alerts.filter((a) => a.instrument_id === id))
      setAdaptiveHref(day && demoHref(id, 'limit', day.trading_date))
    }).catch(() => undefined)
    return () => controller.abort()
  }, [])
  useEffect(() => {
    const onPop = () => setDemo(demoInUrl())
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])
  useEffect(() => {
    if (!target) return
    const element = target === 'demo-start' ? starter.current : document.getElementById(target)
    if (target !== 'demo-start') element?.scrollIntoView?.({ block: target === 'claims-title' ? 'start' : 'center' })
    element?.focus({ preventScroll: target !== 'demo-start' })
    setTarget(null)
  }, [target])
  const openDemo = (event: React.MouseEvent) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return
    event.preventDefault()
    window.history.pushState(null, '', DEMO_HREF)
    setDemo(true)
  }
  const leaveDemo = useCallback((next: string) => {
    window.history.replaceState(null, '', '/patent')
    setDemo(false)
    setTarget(next)
  }, [])
  const closeDemo = useCallback(() => leaveDemo('demo-start'), [leaveDemo])
  const choose = (id: string) => { setFilter(null); setTarget(id) }
  return <main id="main" className="page page-patent">
    {demo && <div className="wrap"><PatentDemo onClose={closeDemo} onClaims={() => leaveDemo('claims-title')} /></div>}
    <header className="wrap patent-opening">
      <p className="eyebrow">PATENT APPLICATION</p>
      <h1 className="display-title">What we applied for, and <em>what runs today.</em></h1>
      <p className="section-intro">{PATENT.title}. The application is published but not granted.</p>
      <p className="patent-standing"><Badge tone="warning">{PATENT.standing}</Badge></p>
      {!demo && <a ref={starter} className="button button-primary button-lg patent-start" href={DEMO_HREF} onClick={openDemo}><Play size={16} aria-hidden="true" /> Show me the patent idea in 60 seconds</a>}
    </header>
    <section className="wrap patent-record" aria-labelledby="record-title">
      <div>
        <h2 id="record-title" className="display-title small">The application</h2>
        <dl className="patent-facts">{FACTS.map(([term, value]) => <div key={term}><dt>{term}</dt><dd>{value}{value === PATENT.number && <CopyButton text={PATENT.number} label="Copy application number" />}</dd></div>)}</dl>
        <p className="note">You can check the status with the application number on the <a className="inline-link" href={PATENT.registry} target="_blank" rel="noreferrer">Indian Patent Office website <ExternalLink size={11} aria-hidden="true" /></a>.</p>
      </div>
      <figure className="patent-image"><img src={record} width={1308} height={1084} loading="lazy" alt={`Patent office record: application number ${PATENT.number}, ordinary application, filed 14/11/2026, applicant ${PATENT.applicant}, published 18/12/2026, status Awaiting Request for Examination`} />
        <figcaption>Record from the Indian Patent Office. E-mail addresses are hidden.</figcaption></figure>
    </section>
    <section className="wrap" aria-labelledby="claims-title">
      <h2 id="claims-title" tabIndex={-1} className="display-title small">Claims and software</h2>
      <p className="state-inline">This page maps our software to the wording of our application. It is not a legal opinion.</p>
      <CoverageBar claims={CLAIMS} statusText={STATUS_TEXT} onChoose={choose} />
      <div className="claim-filters" role="group" aria-label="Filter by status">
        <button type="button" className="chip-button" aria-pressed={filter === null} onClick={() => setFilter(null)}>All {all.length}</button>
        {ORDER.map((s) => <button type="button" key={s} className="chip-button" aria-pressed={filter === s} onClick={() => setFilter(filter === s ? null : s)}>{STATUS[s].text} {count(s)}</button>)}
      </div>
      <p className="note" role="status">{filter ? `Showing ${count(filter)} of ${all.length} elements.` : `${all.length} elements. Links open the feature with Bitcoin as an example; you can switch the instrument there.`}</p>
      <div className="claims">{shown.map((claim) => <article key={claim.id} className="claim-card" aria-labelledby={`c-${claim.id.replace(/\W/g, '')}`}>
        <header><p className="eyebrow">{claim.id}</p><h3 id={`c-${claim.id.replace(/\W/g, '')}`}>{claim.title}</h3></header>
        <ul>{claim.elements.map((e) => { const status = STATUS[e.status], Icon = status.icon; return <li key={e.id} id={e.id} tabIndex={-1} className={`claim-element is-${e.status}`}>
          <Icon size={15} aria-hidden="true" className={`text-${status.tone}`} />
          <div><strong>{e.element}</strong><p>{e.note}</p>{e.href && <a className="text-link" href={e.day === 'adaptive_only' && adaptiveHref ? adaptiveHref : e.href}>{e.linkLabel} <ArrowRight size={13} aria-hidden="true" /></a>}</div>
          <Badge tone={status.tone}>{status.text}</Badge></li> })}</ul>
      </article>)}</div>
    </section>
  </main>
}
